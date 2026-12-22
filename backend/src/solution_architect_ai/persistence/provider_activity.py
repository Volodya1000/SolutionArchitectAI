from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.domain.proposals import ProposalStatus
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.models import ChatRow, RunRow
from solution_architect_ai.persistence.proposals.models import ProposalRow


async def generation_in_progress(sessions: async_sessionmaker[AsyncSession]) -> bool:
    active: tuple[RunStatus, ...] = (RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.CANCELLING)
    session: AsyncSession
    async with sessions() as session:
        return bool(
            await session.scalar(
                select(
                    or_(
                        select(RunRow.id).where(RunRow.status.in_(active)).exists(),
                        select(ExtractionRow.id).where(ExtractionRow.status.in_(active)).exists(),
                        select(ChatRow.id)
                        .where(ChatRow.title_generation_status.in_(active))
                        .exists(),
                        select(ProposalRow.id)
                        .where(ProposalRow.state == ProposalStatus.RUNNING)
                        .exists(),
                    )
                )
            )
        )
