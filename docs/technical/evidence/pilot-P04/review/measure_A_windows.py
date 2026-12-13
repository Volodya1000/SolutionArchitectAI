import asyncio,json
from dataclasses import replace
from pathlib import Path
from pydantic import TypeAdapter
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile,StructuredMode
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import ClarificationContextBuilder,clarification_payload_json
from solution_architect_ai.application.internal.context.clarifications.clarification_context_planner import ClarificationContextPlanner
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.prompts.extraction_pipeline import current_extraction_pipeline_versions
from solution_architect_ai.application.internal.workflows.structured_output_generator import StructuredOutputGenerator
from solution_architect_ai.application.models.outbound.structured_models import StructuredMessage
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
class NoModel:
 async def invoke(self,*args):raise AssertionError('Model must not be called')
class CompactPlanner(ClarificationContextPlanner):
 @staticmethod
 def render(context):
  return replace(context,part=replace(context.part,messages=(context.part.messages[0],StructuredMessage(MessageRole.USER,clarification_payload_json(context.payload,context.pipeline_versions)))))
async def main():
 raw=json.loads(Path('/workspace/SolutionArchitectAI/.build/p04/final4/final4-A.json').read_text())
 parsed=TypeAdapter(ParsedDocument).validate_python(raw['parsed'])
 requirements=[RequirementView.model_validate(r) for r in raw['run']['requirements']]
 profile=ModelProfile('gemini-3.1-flash-lite',StructuredMode.JSON_TEXT,12288,6912,256)
 first=ClarificationContextBuilder().build((parsed,),requirements,[],[],profile)
 context=replace(first,pipeline_versions=current_extraction_pipeline_versions())
 generator=StructuredOutputGenerator(NoModel(),GenerationPolicy(1,1800,2,128,60,12000),LangChainTokenCounter(2,chat_prompt=False),TenacityRetryExecutor(),AsyncioTechnicalExecution(),PydanticResponseDecoder())
 result={'head':'283bdd314d181cc4a74ae3d67e9427e4d8911d5e','input':'final4-A','requirements':len(requirements),'fragments':len(context.part.fragments),'initial_compact_chars':len(context.part.messages[1].content),'model_calls':0}
 for name,planner in [('actual',ClarificationContextPlanner(generator,2)),('counterfactual_consistent_compact_render',CompactPlanner(generator,2))]:
  try:
   windows=await planner.plan(context)
   bodies=[json.loads(w.part.messages[1].content) for w in windows]
   result[name]={'window_count':len(windows),'nonempty_requirement_windows':sum(bool(b['requirements']) for b in bodies),'serialized_chars':sum(len(w.part.messages[1].content) for w in windows),'original_text_present':sum('original_text' in r for b in bodies for r in b['requirements']),'candidate_quote_present':sum('candidate_quote' in e for b in bodies for r in b['requirements'] for e in r['evidence']),'coverage_unique_primary':len({str(f.fragment_id) for w in windows for f in w.part.fragments if w.part.owns_source(str(f.fragment_id))})}
  except StructuredGenerationFailure as e:result[name]={'error':str(e.reason),'diagnostic':e.diagnostic}
 Path('.build/p04-review/head283-A-window-measurement.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
asyncio.run(main())
