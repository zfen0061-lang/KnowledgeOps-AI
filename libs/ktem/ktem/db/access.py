"""Bind authenticated Gradio events and database operations to the same user."""

import hashlib
import hmac
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from weakref import WeakSet

from sqlalchemy import event
from sqlalchemy.orm import Session, with_loader_criteria
from sqlmodel import Session as ModelSession
from sqlmodel import select

_actor = ContextVar("knowledgeops_actor", default=None)
_owned_models = WeakSet()


@dataclass(frozen=True)
class Identity:
    user_id: str
    admin: bool


def register_owned(*models):
    _owned_models.update(models)


def checked_owner(owner):
    actor = _actor.get()
    if actor and actor.user_id != owner:
        raise PermissionError("The resource belongs to another account.")
    return owner


@event.listens_for(Session, "do_orm_execute")
def scope_read(execution):
    actor = _actor.get()
    if actor is None or not (
        execution.is_select or execution.is_update or execution.is_delete
    ):
        return
    owner = actor.user_id
    execution.statement = execution.statement.options(
        *(
            with_loader_criteria(
                model, lambda cls: cls.user == owner, include_aliases=True
            )
            for model in list(_owned_models)
        )
    )


@event.listens_for(Session, "before_flush")
def scope_write(session, context, instances):
    actor = _actor.get()
    if actor:
        for row in (*session.new, *session.dirty, *session.deleted):
            if type(row) in _owned_models:
                checked_owner(row.user)


def identity(username, password=None):
    if not username:
        return None
    from ktem.db.engine import engine
    from ktem.db.models import User

    with ModelSession(engine) as session:
        user = session.exec(
            select(User).where(User.username_lower == username.strip().lower())
        ).first()
        if not user:
            return None
        if password is not None:
            digest = hashlib.sha256(password.encode()).hexdigest()
            if not password or not hmac.compare_digest(digest, user.password):
                return None
        return Identity(user.id, user.admin)


def authenticate(username, password):
    return identity(username, password) is not None


def bind_authenticated_events(demo, user_state, admin_ids):
    import gradio as gr

    original = demo.process_api

    @wraps(original)
    async def guarded(block_fn, inputs, state=None, request=None, *args, **kwargs):
        principal = identity(getattr(request, "username", None))
        if principal is None:
            raise gr.Error("请先登录。")
        event_id = block_fn if isinstance(block_fn, int) else block_fn._id
        if event_id in admin_ids and not principal.admin:
            raise gr.Error("此操作需要管理员权限。")
        if state is not None:
            state[user_state._id] = principal.user_id
        token = _actor.set(principal)
        try:
            return await original(block_fn, inputs, state, request, *args, **kwargs)
        finally:
            _actor.reset(token)

    demo.process_api = guarded
