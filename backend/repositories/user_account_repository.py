from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models.user_account import UserAccount


class UserAccountRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_pk: int) -> UserAccount | None:
        return self.db.get(UserAccount, user_pk)

    def get_by_user_id(self, user_id: str) -> UserAccount | None:
        stmt = select(UserAccount).where(UserAccount.user_id == user_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def create(self, *, user_id: str, nickname: str | None = None) -> UserAccount:
        entity = UserAccount(user_id=user_id, nickname=nickname)
        self.db.add(entity)
        self.db.flush()
        return entity

    def get_or_create(self, *, user_id: str, nickname: str | None = None) -> UserAccount:
        entity = self.get_by_user_id(user_id)
        if entity:
            if nickname and entity.nickname != nickname:
                entity.nickname = nickname
                self.db.flush()
            return entity
        return self.create(user_id=user_id, nickname=nickname)
