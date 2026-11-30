
/** Bug 严重程度 */
export type BugSeverity =
  | 'critical'
  | 'high'
  | 'medium'
  | 'low'
  | 'info'

/** Bug 验证状态 */
export type ValidationStatus =
  | 'pending'
  | 'verified'
  | 'rejected'
  | 'needs_review'

/** 单个 Bug 诊断结果 */
export interface BugFinding {
  title: string
  severity: BugSeverity
  bug_type: string
  file: string
  line: number | null
  description: string
  evidence: string
  root_cause: string
  suggested_fix: string
  confidence: number
  validation_status: ValidationStatus
  repair_eligible: boolean
  validation_messages: string[]
}

/** 仓库整体诊断结果 */
export interface RepositoryDiagnosis {
  overall_assessment: string
  findings: BugFinding[]
  test_recommendations: string[]
  summary: string
}

/** LLM 调用统计 */
export interface LLMMetaResponse {
  model: string
  request_id: string | null
  prompt_tokens: number | null
  completion_tokens: number | null
  total_tokens: number | null
  finish_reason: string | null
  latency_ms: number | null
}

/** Bug 验证统计 */
export interface ValidationSummaryResponse {
  total_findings: number
  status_counts: Record<string, number>
}

/** 仓库诊断响应 */
export interface DiagnosisResponse {
  repository_path: string
  diagnosis: RepositoryDiagnosis
  raw_llm_response: string
  prompt_metadata: Record<string, unknown>
  llm_metadata: LLMMetaResponse
  change_metadata: Record<string, unknown>
  validation_summary: ValidationSummaryResponse
}

/** 问题驱动诊断的检索上下文 */
export interface ProblemContextResponse {
  problem_description: string
  problem_summary: string
  search_terms: string[]
  retrieval: Record<string, unknown>
  pipeline_summary: Record<string, unknown>
}

/** 问题驱动诊断响应 */
export interface ProblemDiagnosisResponse
  extends DiagnosisResponse {
  problem_context: ProblemContextResponse
}

/** 问题驱动诊断请求 */
export interface ProblemDiagnosisRequest {
  problem_description: string
}
