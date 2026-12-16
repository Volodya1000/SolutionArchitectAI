import json
from hashlib import sha256
from typing import Final

import pytest

from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    HISTORICAL,
    current_extraction_pipeline_versions,
    supports_pipeline_resume,
)
from solution_architect_ai.application.internal.prompts.revisions import (
    CONFLICTS,
    EXTRACTIONS,
    QUESTIONS,
    REVIEWS,
    PromptRevision,
    conflict_contract,
    extraction_revision,
    questions_contract,
    review_contract,
)
from solution_architect_ai.application.models.inbound.extraction_pipeline_models import (
    ExtractionPipelineVersions,
)

# Captured from d1b1a42f. These hashes pin recovery inputs, not wording quality.
BASELINE: Final[set[str]] = {
    # 8c158345 / clarify-26 and clarify-review-25
    "029849aaad50d7de705bfb8e0464c578c5efe24c7fdc3bb6184f364ce899d77c",
    # 62a9bdaa / clarify-25 and clarify-review-24
    "4ba24744e3ba0101ada82770d0a2752ce6cb126e883c621d0d288cdf3697ef22",
    # 9299e576 / first clarify-24 candidate
    "6c6c76de301f956f2d10e61000533f30a268d48ec0e4f60480bc808c4aeacfa0",
    # 2f72f012 / clarification-8
    "1a06fa9259bf80661d03c777ebceff1b51c883e0d03938c3b18e3f1ab885f1ed",
    # 4fb051d2
    "98df0296d99303a5c1969991d165127478e4783f3ef211bb565d546e4dac0c6f",
    # 294b468d
    "d95e46f1002330926b12a7091ee1ec8abce7ad5d14d052bc25d997192dd146c5",
    # fd0ed2b9
    "1a236d4d1ea16360bf894f8462b36cbe0d4a8ac15a0bf9efc815729e6f94c247",
    # 46f5fee3
    "48cf5431d0837aba13025605d70c8267471bbf48ca852f45404293494311ed86",
    # c86fd4cd
    "9f9d83ef50fbfcb49b486d3a2ef943e36b6448f6607ff501d79b7aa36ca9508a",
    # 6ca43603
    "b07bc1155fc583a19057262ffe115468ba94aa30a17eac235c055515d8babe57",
    # dcf818c5
    "c06566876e0e42513e92ec8fb81119177a253fdaf9a40900061513ebfc1a8749",
    # c95e26ef, the first release with structured-5 and adaptive-context-2.
    "41a8e3de75bc2547616c0fa225a46c9eeb5c5d98a400e70d3cfe28a0148b0d62",
    # 9ebd4126, the pre-registered candidate.
    "54ededad899923dbfd59ebc99a09aada2a57e7e8a6de36f0488dc22acda4e25b",
    "09fb02b38f1d5577cb1f45281ae98313c86568205991b8f151b1532920c5a743",
    "56023b1f719d473bf2a5dbfa614b7f380bb72e25c8b9e0a12796609336be65ca",
    "65bdfb12308c18877fe47a18090c38439e613c7781ffa546916222914eee7cb2",
    "556e88205085e6b100a95791638d80bbbc7ed7e38750af9a3b68fedd6fbee419",
    "172cc78fc799a47e71bea56c4d66660818df5fcd2d2704b12fa5758a2d9c4b26",
    "6af8dc8d41cb6b5833980ad18ce5ffcfcad9eb77417c71c391c61d190a1bb33e",
    "7ce10ac4996995913a56686d623260ab2faf3687c6e7dca34f9b7faa8a4fbfc4",
    "dd7491d8cbca7316a10a8ce20ea0d6a2d30e145e910d4ecd948d2a528324f784",
    "f3fef72793c801adcb3a8b68f9db3866d43dc17c94314ea974dbb6c7b66b6785",
    "fe7e380ef3eb3193e18da14afa9c81c41d386e5c8ef06d14479f5ae43e7de00e",
    "4b62fd55d5eeca21bb1aa9ce3a53ccda207dac8aa69e87d9b04e4ce0550a5352",
    "a11725364204611f5136c2d4c919b3dda3a9b668482e02fc32912635f3d44a50",
}


def release_hash(versions: ExtractionPipelineVersions) -> str:
    prompts: tuple[PromptRevision, ...] = (
        extraction_revision(versions.extraction_prompt_version),
        questions_contract(versions),
        review_contract(versions),
        conflict_contract(versions),
    )
    data: str = "".join(p.text_hash for p in prompts) + json.dumps(
        versions.model_dump(), sort_keys=True
    )
    return sha256(data.encode()).hexdigest()


def test_all_baseline_releases_are_recoverable_with_the_original_text() -> None:
    releases: list[ExtractionPipelineVersions] = [r.versions() for r in HISTORICAL]
    assert {release_hash(v) for v in releases} >= BASELINE
    releases.append(current_extraction_pipeline_versions())
    assert len(releases) == len({v.model_dump_json() for v in releases})
    for versions in releases:
        restored: ExtractionPipelineVersions = ExtractionPipelineVersions.model_validate_json(
            versions.model_dump_json()
        )
        assert supports_pipeline_resume(restored)
        assert (
            extraction_revision(restored.extraction_prompt_version).output
            == restored.extraction_contract_version
        )
        assert questions_contract(restored).check_rows == (
            restored.clarification_contract_version
            in {
                "clarification-3",
                "clarification-4",
                "clarification-5",
                "clarification-6",
                "clarification-7",
                "clarification-8",
            }
        )
        assert questions_contract(restored).inputs.selection == (
            restored.clarification_contract_version
            in {
                "clarification-2",
                "clarification-3",
                "clarification-4",
                "clarification-5",
                "clarification-6",
                "clarification-7",
                "clarification-8",
            }
        )


def test_revision_ids_are_unique_and_unknown_text_is_not_current() -> None:
    revisions: tuple[PromptRevision, ...] = (*EXTRACTIONS, *QUESTIONS, *REVIEWS, *CONFLICTS)
    assert len({p.version for p in revisions}) == len(revisions)
    with pytest.raises(ValueError, match="unsupported_prompt_revision"):
        extraction_revision("extract-future")


@pytest.mark.parametrize("field", list(ExtractionPipelineVersions.model_fields))
def test_partial_and_mixed_releases_fail_closed(field: str) -> None:
    assert not supports_pipeline_resume(None)
    versions: ExtractionPipelineVersions = current_extraction_pipeline_versions()
    setattr(versions, field, None)
    assert not supports_pipeline_resume(versions)
    assert supports_pipeline_resume(current_extraction_pipeline_versions())
    assert not supports_pipeline_resume(
        ExtractionPipelineVersions.model_validate(
            {**HISTORICAL[0].versions().model_dump(), "clarification_prompt_version": "clarify-14"}
        )
    )
