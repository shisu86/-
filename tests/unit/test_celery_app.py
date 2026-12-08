"""Celery 配置与路由：确保队列划分和「完成才确认」语义不被误改。"""
from app.celery_app import (
    ALL_QUEUES,
    QUEUE_EMBED,
    QUEUE_MAINTENANCE,
    QUEUE_PARSE,
    celery_app,
)
from app.tasks.embed import embed_document_task
from app.tasks.ingest import parse_document_task
from app.tasks.reconcile import reconcile_index_task
from app.settings import settings


def test_all_queues_declared():
    names = {queue.name for queue in celery_app.conf.task_queues}
    assert names == set(ALL_QUEUES)


def test_acks_late_without_prefetch_burst():
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert celery_app.conf.worker_prefetch_multiplier == 1


def test_ingest_task_routed_to_parse_queue():
    route = celery_app.amqp.router.route({}, parse_document_task.name)
    assert route["queue"].name == QUEUE_PARSE


def test_embed_task_routed_to_embed_queue():
    route = celery_app.amqp.router.route({}, embed_document_task.name)
    assert route["queue"].name == QUEUE_EMBED


def test_reconcile_task_routed_to_maintenance_queue():
    route = celery_app.amqp.router.route({}, reconcile_index_task.name)
    assert route["queue"].name == QUEUE_MAINTENANCE


def test_reconcile_beat_scheduled():
    schedule = celery_app.conf.beat_schedule["reconcile-index"]
    assert schedule["task"] == "app.tasks.reconcile.reconcile_index"
    assert schedule["schedule"] == settings.reconcile_interval_seconds


def test_task_limits_and_json_only():
    assert celery_app.conf.task_serializer == "json"
    assert celery_app.conf.accept_content == ["json"]
    assert celery_app.conf.task_soft_time_limit > 0
    assert celery_app.conf.task_time_limit >= celery_app.conf.task_soft_time_limit
