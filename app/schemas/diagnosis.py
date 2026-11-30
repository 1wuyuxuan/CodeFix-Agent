
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# Bug 严重程度
BugSeverity = Literal[
    "critical",
    "high",
    "medium",
    "low",
    "info",
]


# Bug 验证状态
ValidationStatus = Literal[
    "pending",
    "verified",
    "rejected",
    "needs_review",
]


class BugFinding(BaseModel):
    """单个 Bug 诊断结果。"""

    model_config = ConfigDict(
        extra="ignore",
        str_strip_whitespace=True,
    )

    # Bug 基本信息
    title: str = Field(
        min_length=1,
        max_length=255,
    )

    severity: BugSeverity

    bug_type: str = Field(
        min_length=1,
        max_length=100,
    )

    # Bug 代码位置
    file: str = Field(
        min_length=1,
        max_length=1024,
    )

    line: int | None = Field(
        default=None,
        ge=1,
    )

    # Bug 分析信息
    description: str = Field(
        min_length=1,
    )

    evidence: str = ""

    root_cause: str = ""

    suggested_fix: str = ""

    confidence: float = Field(
        ge=0.0,
        le=1.0,
    )

    # 系统验证信息
    validation_status: ValidationStatus = "pending"

    # 是否满足自动修复的基础准入条件
    # True 不代表 Bug 已经得到最终证实
    repair_eligible: bool = False

    validation_messages: list[str] = Field(
        default_factory=list,
    )


class RepositoryDiagnosis(BaseModel):
    """代码仓库整体诊断结果。"""

    model_config = ConfigDict(
        extra="ignore",
        str_strip_whitespace=True,
    )

    # 整体评估
    overall_assessment: str = Field(
        min_length=1,
    )

    # Bug 列表
    findings: list[BugFinding] = Field(
        default_factory=list,
    )

    # 测试建议
    test_recommendations: list[str] = Field(
        default_factory=list,
    )

    # 诊断总结
    summary: str = Field(
        min_length=1,
    )


class LLMMetaResponse(BaseModel):
    """LLM 调用统计信息。"""

    model: str
    request_id: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    finish_reason: str | None = None
    latency_ms: float | None = None


class ValidationSummaryResponse(BaseModel):
    """Bug 验证统计信息。"""

    total_findings: int
    status_counts: dict[str, int] = Field(
        default_factory=dict,
    )


class DiagnosisResponse(BaseModel):
    """仓库 Bug 诊断响应模型。"""

    repository_path: str

    diagnosis: RepositoryDiagnosis

    raw_llm_response: str

    prompt_metadata: dict[str, Any] = Field(
        default_factory=dict,
    )

    llm_metadata: LLMMetaResponse

    change_metadata: dict[str, Any] = Field(
        default_factory=dict,
    )

    validation_summary: ValidationSummaryResponse


class ProblemContextResponse(BaseModel):
    """问题驱动诊断的检索上下文。"""

    problem_description: str
    problem_summary: str = ""

    search_terms: list[str] = Field(
        default_factory=list,
    )

    retrieval: dict[str, Any] = Field(
        default_factory=dict,
    )

    pipeline_summary: dict[str, Any] = Field(
        default_factory=dict,
    )


class ProblemDiagnosisResponse(DiagnosisResponse):
    """问题驱动 Bug 诊断响应模型。"""

    problem_context: ProblemContextResponse


class ProblemDiagnosisRequest(BaseModel):
    """用户问题驱动诊断请求模型。"""

    model_config = ConfigDict(
        str_strip_whitespace=True,
    )

    problem_description: str = Field(
        min_length=1,
        max_length=5000,
        description="用户描述的 Bug 现象",
    )