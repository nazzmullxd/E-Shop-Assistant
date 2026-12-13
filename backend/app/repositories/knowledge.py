"""Published and administrative knowledge-article queries."""

from __future__ import annotations

from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session

from app.models.ai import KnowledgeArticle
from app.repositories.base import BaseRepository


class KnowledgeArticleRepository(BaseRepository[KnowledgeArticle]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, KnowledgeArticle)

    def search_published(self, *, query: str, limit: int = 3) -> list[KnowledgeArticle]:
        """Search only published articles and rank by the number of matching terms."""
        terms = list(dict.fromkeys(token for token in query.lower().split() if len(token) >= 2))[:8]
        statement = select(KnowledgeArticle).where(KnowledgeArticle.is_published.is_(True))
        if terms:
            predicates = []
            score_parts = []
            for term in terms:
                escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                pattern = f"%{escaped}%"
                match = or_(
                    KnowledgeArticle.title.ilike(pattern, escape="\\"),
                    KnowledgeArticle.category.ilike(pattern, escape="\\"),
                    KnowledgeArticle.content.ilike(pattern, escape="\\"),
                )
                predicates.append(match)
                score_parts.append(case((match, 1), else_=0))
            statement = statement.where(or_(*predicates)).order_by(sum(score_parts).desc())
        return list(
            self.session.scalars(
                statement.order_by(
                    KnowledgeArticle.published_at.desc().nullslast(),
                    KnowledgeArticle.updated_at.desc(),
                    KnowledgeArticle.id.desc(),
                ).limit(max(1, min(limit, 5)))
            ).all()
        )

    def page(self, *, limit: int, offset: int):
        return self._filtered_page(
            limit=limit,
            offset=offset,
            order_by=(KnowledgeArticle.updated_at.desc(), KnowledgeArticle.id.desc()),
        )

    def get_for_update(self, article_id: int) -> KnowledgeArticle | None:
        return self.session.scalar(
            select(KnowledgeArticle).where(KnowledgeArticle.id == article_id).with_for_update()
        )
