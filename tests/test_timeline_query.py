"""Tests for P3.8 — Internal Timeline Query API: Keyset pagination & coverage resolution.

Verifies §F.12:
- Every query result carries RetentionCoverage (mandatory on every page, including empty ones)
- Three-valued recurrence answer ("yes", "no_within_retention", "unknown_insufficient_coverage")
- Empty result outside retention is distinguishable from genuine no-matches
- Keyset pagination visits every row exactly once with no skips or duplicates
- Cursors are opaque, contain no rowids, and reject mismatched query fingerprints
- Deterministic total ordering on all queries (ordered by occurred_at_utc ASC, event_id ASC)
- Activity for actor requires full identity (pid:pid@create_time), rejecting bare PID contamination
- Similarity scoring uses integer-only buckets and breaks ties by episode_id ASC
"""
from __future__ import annotations

import base64
import json
import pathlib
from datetime import UTC, datetime, timedelta

import pytest

from cortex_v1.core.clock import ManualClock
from cortex_v1.core.configuration import StorageConfig
from cortex_v1.core.contracts import ObservationStatus
from cortex_v1.core.detection.contracts import (
    Confidence,
    Detection,
    EvidenceKind,
    EvidenceRef,
    Severity,
)
from cortex_v1.core.episodes.contracts import (
    CorrelationKey,
    CorrelationKind,
    Episode,
    EpisodeCloseReason,
    EpisodeState,
)
from cortex_v1.core.episodes.engine import EpisodeChange, EpisodeChangeKind
from cortex_v1.core.events.envelope import (
    ActorRef,
    Completeness,
    Event,
    EventLane,
    EventQuality,
    EventType,
    RefKind,
)
from cortex_v1.core.events.payloads import ProcessStartedPayload
from cortex_v1.core.storage.engine import StorageEngine
from cortex_v1.core.storage.repositories.detections import DetectionRepository
from cortex_v1.core.storage.repositories.episodes import EpisodeRepository
from cortex_v1.core.storage.repositories.events import EventRepository
from cortex_v1.core.timeline.contracts import (
    EpisodeSimilarityBand,
    InvalidCursorError,
    RecurrenceAnswer,
    RetentionCoverage,
    TimelinePage,
)
from cortex_v1.core.timeline.queries import TimelineEngine

_T0 = datetime(2026, 8, 23, 10, 0, 0, tzinfo=UTC)
_T1 = datetime(2026, 8, 23, 10, 10, 0, tzinfo=UTC)
_T2 = datetime(2026, 8, 23, 10, 20, 0, tzinfo=UTC)

_QUALITY = EventQuality(
    completeness=Completeness.COMPLETE,
    source_status=ObservationStatus.SUCCESS,
    sampling_interval_seconds=1.0,
    notes=(),
)

_ACTOR_1 = ActorRef(kind=RefKind.PROCESS, identity="pid:100@1700000000.000000", display_name="app.exe")
_ACTOR_2 = ActorRef(kind=RefKind.PROCESS, identity="pid:100@1700005000.000000", display_name="reused.exe")


def _make_event(
    event_id: str,
    occurred_at: datetime,
    actor: ActorRef = _ACTOR_1,
    event_type: EventType = EventType.PROCESS_STARTED,
) -> Event[ProcessStartedPayload]:
    return Event(
        event_id=event_id,
        event_type=event_type,
        schema_version=1,
        lane=EventLane.CRITICAL,
        occurred_at_utc=occurred_at,
        observed_at_utc=occurred_at,
        monotonic_ts=occurred_at.timestamp(),
        source_observation_ids=("obs-1",),
        actor=actor,
        resource=None,
        payload=ProcessStartedPayload(
            actor.display_name, 100, 1700000000.0, str(actor.display_name), "user", None, None
        ),
        quality=_QUALITY,
        coalesced_count=1,
    )


def _make_detection(
    detection_id: str,
    rule_id: str,
    scope_key: str,
    detected_at: datetime,
) -> Detection:

    return Detection(
        detection_id=detection_id,
        rule_id=rule_id,
        rule_version="1.0.0",
        scope_key=scope_key,
        detected_at_utc=detected_at,
        window_start_utc=detected_at - timedelta(seconds=60),
        window_end_utc=detected_at,
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        summary=f"Detection {rule_id} triggered on {scope_key}",
        evidence=(EvidenceRef(kind=EvidenceKind.EVENT, identifier="evt-001"),),
        evidence_truncated=False,
        limitations=("sampling observer bounds",),
        recurrence_count=1,
        first_seen_utc=detected_at,
        last_seen_utc=detected_at,
    )


def _make_episode(
    episode_id: str,
    primary_actor: ActorRef,
    opened_at: datetime,
    last_activity_at: datetime,
    event_count: int = 1,
    summary: str = "app.exe: 1 event",
) -> Episode:
    corr_key = CorrelationKey(kind=CorrelationKind.ACTOR, identity=primary_actor.identity)
    return Episode(
        episode_id=episode_id,
        episode_version=1,
        correlation_key=corr_key,
        state=EpisodeState.CLOSED,
        opened_at_utc=opened_at,
        last_activity_at_utc=last_activity_at,
        closed_at_utc=last_activity_at,
        close_reason=EpisodeCloseReason.QUIESCENCE,
        merged_into_episode_id=None,
        continues_from_episode_id=None,
        primary_actor=primary_actor,
        actors=(primary_actor,),
        event_ids=(),
        event_ids_truncated=False,
        event_count=event_count,
        detection_ids=(),
        detection_count=0,
        completeness=Completeness.COMPLETE,
        confidence=Confidence.LOW,
        summary=summary,
        observed_effects=(),
        missing_evidence=("sampling observer cannot observe between intervals",),
        contrary_evidence=(),
    )


def _setup_storage(tmp_path: pathlib.Path) -> tuple[StorageEngine, TimelineEngine]:

    db_file = tmp_path / "timeline_test.db"
    config = StorageConfig(database_path=db_file, max_page_size=5)
    engine = StorageEngine(config, clock=ManualClock())
    engine.start()
    timeline = TimelineEngine(config=config, storage_engine=engine)
    return engine, timeline


# ---------------------------------------------------------------------------
# P3.8 Tests
# ---------------------------------------------------------------------------


@pytest.mark.storage
def test_every_query_result_carries_retention_coverage(tmp_path: pathlib.Path) -> None:
    """The silent-gap failure: every TimelinePage must have a valid RetentionCoverage object."""
    engine, timeline = _setup_storage(tmp_path)
    event_repo = EventRepository()

    # Seed 2 events
    engine.submit(event_repo.append(_make_event("evt-1", _T0), _T0))
    engine.submit(event_repo.append(_make_event("evt-2", _T1), _T1))
    engine.stop(timeout_seconds=2.0)

    page = timeline.what_happened(from_utc=_T0, to_utc=_T2)
    assert isinstance(page, TimelinePage)
    assert isinstance(page.coverage, RetentionCoverage)
    assert page.coverage.requested_from_utc == _T0
    assert page.coverage.requested_to_utc == _T2
    assert page.coverage.earliest_retained_utc == _T0
    assert page.coverage.latest_retained_utc == _T1
    assert page.coverage.fully_covered is True
    assert page.coverage.uncovered_reason is None


@pytest.mark.storage
def test_empty_result_outside_retention_is_distinguishable_from_no_matches(tmp_path: pathlib.Path) -> None:
    """The central honesty bug: querying outside retained range reports fully_covered=False and an uncovered_reason."""
    engine, timeline = _setup_storage(tmp_path)
    event_repo = EventRepository()

    # Retained events start at _T1
    engine.submit(event_repo.append(_make_event("evt-1", _T1), _T1))
    engine.stop(timeout_seconds=2.0)

    # Query range begins way before earliest retained event (_T0 < _T1)
    page = timeline.what_happened(from_utc=_T0, to_utc=_T2)
    assert isinstance(page.coverage, RetentionCoverage)
    assert page.coverage.fully_covered is False
    assert page.coverage.uncovered_reason is not None
    assert "retained" in page.coverage.uncovered_reason.lower()


@pytest.mark.storage
def test_page_size_is_capped_regardless_of_requested_limit(tmp_path: pathlib.Path) -> None:
    """Unbounded result sets: requesting limit=10000 must still be capped by max_page_size."""
    engine, timeline = _setup_storage(tmp_path)
    event_repo = EventRepository()

    # Insert 10 events (configured max_page_size is 5)
    for i in range(10):
        t = _T0 + timedelta(seconds=i * 10)
        engine.submit(event_repo.append(_make_event(f"evt-{i:02d}", t), t))
    engine.stop(timeout_seconds=2.0)

    page = timeline.what_happened(from_utc=_T0, to_utc=_T2, limit=1000)
    assert len(page.items) == 5  # capped at max_page_size
    assert page.next_cursor is not None


@pytest.mark.storage
def test_keyset_pagination_visits_every_row_exactly_once(tmp_path: pathlib.Path) -> None:
    """Skipped or duplicated rows: paginating via next_cursor visits all rows once in order."""
    engine, timeline = _setup_storage(tmp_path)
    event_repo = EventRepository()

    expected_ids = [f"evt-{i:02d}" for i in range(12)]
    for i, eid in enumerate(expected_ids):
        t = _T0 + timedelta(seconds=i * 10)
        engine.submit(event_repo.append(_make_event(eid, t), t))
    engine.stop(timeout_seconds=2.0)

    collected_ids: list[str] = []
    cursor: str | None = None

    while True:
        page = timeline.what_happened(from_utc=_T0, to_utc=_T2, limit=5, cursor=cursor)
        collected_ids.extend(item.item_id for item in page.items)
        if page.next_cursor is None:
            break
        cursor = page.next_cursor

    assert collected_ids == expected_ids


@pytest.mark.storage
def test_cursor_from_a_different_query_is_rejected(tmp_path: pathlib.Path) -> None:
    """Cross-query cursor reuse: cursor generated for query A must be rejected by query B."""
    engine, timeline = _setup_storage(tmp_path)
    event_repo = EventRepository()

    for i in range(6):
        t = _T0 + timedelta(seconds=i * 10)
        engine.submit(event_repo.append(_make_event(f"evt-{i}", t), t))
    engine.stop(timeout_seconds=2.0)

    # Generate cursor for query A (actor = None)
    page_a = timeline.what_happened(from_utc=_T0, to_utc=_T2, limit=2)
    cursor_a = page_a.next_cursor
    assert cursor_a is not None

    # Pass cursor_a to query B (actor filter applied) -> must raise InvalidCursorError
    with pytest.raises(InvalidCursorError):
        timeline.what_happened(from_utc=_T0, to_utc=_T2, actor="pid:999@1.0", cursor=cursor_a)


@pytest.mark.storage
def test_cursor_is_opaque_and_contains_no_rowid(tmp_path: pathlib.Path) -> None:
    """Leaking internal ids: decoded cursor JSON must contain only ('k', 'q') keys, zero rowid."""
    engine, timeline = _setup_storage(tmp_path)
    event_repo = EventRepository()

    for i in range(6):
        t = _T0 + timedelta(seconds=i * 10)
        engine.submit(event_repo.append(_make_event(f"evt-{i}", t), t))
    engine.stop(timeout_seconds=2.0)

    page = timeline.what_happened(from_utc=_T0, to_utc=_T2, limit=2)
    cursor = page.next_cursor
    assert cursor is not None

    decoded = json.loads(base64.b64decode(cursor.encode("ascii")).decode("utf-8"))
    assert set(decoded.keys()) == {"k", "q"}
    assert "rowid" not in decoded
    assert "id" not in decoded


@pytest.mark.storage
def test_ordering_is_total_and_stable_across_two_identical_queries(tmp_path: pathlib.Path) -> None:
    """Unstable ordering: identical queries return items in the exact same deterministic order."""
    engine, timeline = _setup_storage(tmp_path)
    event_repo = EventRepository()

    # Events at identical timestamps
    for eid in ("evt-c", "evt-a", "evt-b"):
        engine.submit(event_repo.append(_make_event(eid, _T0), _T0))
    engine.stop(timeout_seconds=2.0)

    page1 = timeline.what_happened(from_utc=_T0, to_utc=_T2)
    page2 = timeline.what_happened(from_utc=_T0, to_utc=_T2)

    ids1 = [item.item_id for item in page1.items]
    ids2 = [item.item_id for item in page2.items]

    assert ids1 == ["evt-a", "evt-b", "evt-c"]
    assert ids1 == ids2


@pytest.mark.storage
def test_activity_for_actor_uses_full_identity_not_bare_pid(tmp_path: pathlib.Path) -> None:
    """PID-reuse contamination: activity_for_actor filters by full actor identity."""
    engine, timeline = _setup_storage(tmp_path)
    event_repo = EventRepository()

    # Event for Actor 1 (pid 100 @ t=1700000000)
    engine.submit(event_repo.append(_make_event("evt-1", _T0, actor=_ACTOR_1), _T0))
    # Event for Actor 2 (reused pid 100 @ t=1700005000)
    engine.submit(event_repo.append(_make_event("evt-2", _T1, actor=_ACTOR_2), _T1))
    engine.stop(timeout_seconds=2.0)

    # Query for ACTOR_1 must ONLY return evt-1
    page1 = timeline.activity_for_actor(actor_identity=_ACTOR_1.identity, from_utc=_T0, to_utc=_T2)
    assert len(page1.items) == 1
    assert page1.items[0].item_id == "evt-1"

    # Query for bare pid must fail or return empty
    page_bare = timeline.activity_for_actor(actor_identity="100", from_utc=_T0, to_utc=_T2)
    assert len(page_bare.items) == 0


@pytest.mark.storage
def test_similar_episodes_score_is_integer_and_deterministic(tmp_path: pathlib.Path) -> None:
    """Float non-determinism: score must be an int, and rankings deterministic across calls."""
    engine, timeline = _setup_storage(tmp_path)
    ep_repo = EpisodeRepository()

    ep_target = _make_episode("ep-target", _ACTOR_1, _T0, _T0 + timedelta(seconds=20), summary="app.exe: 1 event")
    ep_similar = _make_episode("ep-similar", _ACTOR_1, _T0, _T0 + timedelta(seconds=25), summary="app.exe: 2 events")
    ep_diff = _make_episode("ep-different", _ACTOR_2, _T0, _T0 + timedelta(seconds=2000), summary="reused.exe: 5 events")

    engine.submit(ep_repo.apply(EpisodeChange(kind=EpisodeChangeKind.CLOSED, episode=ep_target), _T0))
    engine.submit(ep_repo.apply(EpisodeChange(kind=EpisodeChangeKind.CLOSED, episode=ep_similar), _T0))
    engine.submit(ep_repo.apply(EpisodeChange(kind=EpisodeChangeKind.CLOSED, episode=ep_diff), _T0))
    engine.stop(timeout_seconds=2.0)

    sims1 = timeline.similar_episodes(episode_id="ep-target")
    sims2 = timeline.similar_episodes(episode_id="ep-target")

    assert len(sims1) == 2
    assert isinstance(sims1[0].score, int)
    assert isinstance(sims1[0].band, EpisodeSimilarityBand)
    assert sims1[0].episode_id == "ep-similar"
    assert sims1 == sims2


@pytest.mark.storage
def test_similar_episodes_ties_are_broken_by_episode_id(tmp_path: pathlib.Path) -> None:
    """Unstable ranking: equal similarity scores must break ties by episode_id ASC."""
    engine, timeline = _setup_storage(tmp_path)
    ep_repo = EpisodeRepository()

    ep_target = _make_episode("ep-target", _ACTOR_1, _T0, _T0 + timedelta(seconds=20))
    # Two episodes with identical characteristics to tie
    ep_b = _make_episode("ep-b", _ACTOR_2, _T0, _T0 + timedelta(seconds=20))
    ep_a = _make_episode("ep-a", _ACTOR_2, _T0, _T0 + timedelta(seconds=20))

    engine.submit(ep_repo.apply(EpisodeChange(kind=EpisodeChangeKind.CLOSED, episode=ep_target), _T0))
    engine.submit(ep_repo.apply(EpisodeChange(kind=EpisodeChangeKind.CLOSED, episode=ep_b), _T0))
    engine.submit(ep_repo.apply(EpisodeChange(kind=EpisodeChangeKind.CLOSED, episode=ep_a), _T0))
    engine.stop(timeout_seconds=2.0)

    sims = timeline.similar_episodes(episode_id="ep-target")
    assert len(sims) == 2
    # Tied score -> ep-a before ep-b
    assert sims[0].score == sims[1].score
    assert sims[0].episode_id == "ep-a"
    assert sims[1].episode_id == "ep-b"


@pytest.mark.storage
def test_has_happened_before_returns_three_valued_answer(tmp_path: pathlib.Path) -> None:
    """yes/no hiding insufficient coverage: recurrence query returns three-valued answer."""
    engine, timeline = _setup_storage(tmp_path)
    det_repo = DetectionRepository()

    # 1. No detections at all -> unknown_insufficient_coverage (no retention history)
    ans1 = timeline.has_happened_before("spike.cpu", "system:cpu", before_utc=_T1)
    assert isinstance(ans1, RecurrenceAnswer)
    assert ans1.answer == "unknown_insufficient_coverage"
    assert ans1.occurrence_count == 0

    # 2. Add detection at _T1
    det = _make_detection("det-1", "spike.cpu", "system:cpu", _T1)
    engine.submit(det_repo.append(det, _T1))
    engine.stop(timeout_seconds=2.0)

    # 3. Query after _T1 -> "yes"
    ans2 = timeline.has_happened_before("spike.cpu", "system:cpu", before_utc=_T2)
    assert ans2.answer == "yes"
    assert ans2.occurrence_count == 1
    assert ans2.first_seen_utc == _T1
    assert ans2.last_seen_utc == _T1

    # 4. Query for different rule within retained window -> "no_within_retention"
    ans3 = timeline.has_happened_before("flapping.process", "system:cpu", before_utc=_T2)
    assert ans3.answer == "no_within_retention"
    assert ans3.occurrence_count == 0
