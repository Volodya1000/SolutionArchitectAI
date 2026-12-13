import asyncio,json
from pathlib import Path
from datetime import datetime,timezone
from uuid import uuid4
from backend.test_helpers.document_builders import document
from backend.test_helpers.clarification_models import referenced_requirement
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import ClarificationContextBuilder
from solution_architect_ai.application.internal.workflows.clarifications.clarification_workflow import answer_review_context
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import ClarificationReview
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.workflows.structured_output_generator import StructuredOutputGenerator
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile,StructuredMode
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationQuestion,DecisionResult
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from time import monotonic
class NoModel:
 async def invoke(self,*args):raise AssertionError('No model calls permitted')
async def main():
 docs=[document(uuid4(),f'Unrelated service requirement {i}. '+('Context details. '*120)) for i in range(5)]
 target=document(uuid4(),'Reserve for 3 days. Reserve for 9 days. '+('Relevant context. '*100));docs.append(target)
 req=referenced_requirement(target,target.fragments[0]);q=ClarificationQuestion(id=uuid4(),gap_key='reserve',text='Which reserve duration applies?',basis='Three versus nine days',dependent_decision='Release time',blocking=True,status='answered',requirement_ids=[req.id],sources=req.sources,mandatory_conflict='Different reserve durations')
 decision=DecisionResult(operation_id=uuid4(),run_id=uuid4(),question_id=q.id,question_revision=1,decision_id=uuid4(),kind='answer',text='Use three days, replacing nine.',basis='Owner choice',author_id=uuid4(),author='Owner',created_at=datetime.now(timezone.utc),requirement_ids=[req.id])
 original=ClarificationContextBuilder().build(tuple(docs),[req],[q],[decision],ModelProfile('test',StructuredMode.JSON_TEXT,12288,6912,256))
 selected=answer_review_context(original,q,decision)
 generator=StructuredOutputGenerator(NoModel(),GenerationPolicy(1,10,0,128,0,12000),LangChainTokenCounter(2,chat_prompt=False),TenacityRetryExecutor(),AsyncioTechnicalExecution(),PydanticResponseDecoder())
 review=ClarificationReview(ClarificationAgent(generator));windows=await review.source_review_windows(selected,q,ExecutionBudget(128,monotonic()+10,5,correction_retries=0))
 rows=[]
 for w in windows:
  payload=json.loads(review.clarification_evidence_agent.request(q,w).messages[1].content)
  rows.append({'files':[str(f.file_id) for f in w.part.fragments],'history_ids':[str(x.id) for x in w.payload.history],'decision_ids':[x['decision_id'] for x in payload['decisions']],'current_decision_present':str(decision.decision_id) in [x['decision_id'] for x in payload['decisions']]})
 result={'head':'283bdd314d181cc4a74ae3d67e9427e4d8911d5e','window_count':len(windows),'model_calls':0,'current_question_id':str(q.id),'current_decision_id':str(decision.decision_id),'windows':rows}
 Path('.build/p04-review/head283-answer-windows.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
asyncio.run(main())
