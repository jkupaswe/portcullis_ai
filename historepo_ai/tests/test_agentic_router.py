from server.agentic_router import AgenticRouter, JobState


def test_cancel_job_marks_cancelled():
    router = AgenticRouter()
    job_id = router.create_job("full_analysis")

    cancelled = router.cancel_job(job_id)

    assert cancelled is True
    status = router.get_job_status(job_id)
    assert status is not None
    assert status["state"] == JobState.CANCELLED.value


def test_cancel_job_unknown_returns_false():
    router = AgenticRouter()

    cancelled = router.cancel_job("missing")

    assert cancelled is False
