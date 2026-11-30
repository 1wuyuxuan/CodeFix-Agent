/** 修复任务状态 */
export type RepairTaskStatus =
  | 'pending'
  | 'running'
  | 'awaiting_review'
  | 'applying'
  | 'completed'
  | 'failed'
  | 'rejected'

/** 测试状态 */
export type RepairTestStatus =
  | 'not_run'
  | 'passed'
  | 'failed'
  | 'timeout'

/** 回滚状态 */
export type RepairRollbackStatus =
  | 'not_attempted'
  | 'succeeded'
  | 'failed'
  | 'unknown'
/** 修复任务优先级 */
export type RepairPriority =
  | 'low'
  | 'medium'
  | 'high'

/** 修复任务 */
export interface RepairTask {
  id: number
  repository_id: number
  title: string
  description: string
  status: RepairTaskStatus
  priority: RepairPriority
  branch_name: string | null
  base_commit: string | null
  attempt_count: number
  error_message: string | null
  created_at: string
  updated_at: string
  started_at: string | null
  completed_at: string | null
}

/** 修复过程记录 */
export interface RepairRecord {
  id: number
  repair_task_id: number
  attempt_number: number
  llm_provider: string | null
  model_name: string | null
  diagnosis: string
  root_cause: string | null
  patch_diff: string | null
  target_file: string | null
  source_file_hash: string | null
  test_command: string | null
  test_output: string | null
  test_status: RepairTestStatus
  rollback_status: RepairRollbackStatus
  rollback_message: string | null
  error_message: string | null
  created_at: string
}

/** 创建修复任务 */
export interface RepairTaskCreate {
  repository_id: number
  title: string
  description: string
  priority?: RepairPriority
  branch_name?: string | null
  base_commit?: string | null
}

/** 更新修复任务 */
export interface RepairTaskUpdate {
  title?: string
  description?: string
  priority?: RepairPriority
}

/** 修复任务查询参数 */
export interface RepairTaskListParams {
  repository_id?: number
  status?: string
  skip?: number
  limit?: number
}

/** 提交修复失败结果 */
export interface RepairAttemptFinish {
  repair_record_id: number
  diagnosis: string
  root_cause?: string | null
  patch_diff?: string | null
  test_command?: string | null
  test_output?: string | null
  test_status?: 'not_run' | 'failed' | 'timeout'
  task_status?: 'failed'
  error_message?: string | null
}

/** 修复任务及修复记录 */
export interface RepairAttemptResponse {
  task: RepairTask
  record: RepairRecord
}

/** 提交补丁审核 */
export interface RepairPatchSubmit {
  repair_record_id: number
  diagnosis: string
  patch_diff: string
  root_cause?: string | null
}

/** 拒绝补丁 */
export interface RepairReviewReject {
  reason: string
}
