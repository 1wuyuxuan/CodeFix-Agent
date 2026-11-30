
import axios from 'axios'

import type {
  RepairTask,
  RepairRecord,
  RepairTaskCreate,
  RepairTaskUpdate,
  RepairTaskListParams,
  RepairAttemptFinish,
  RepairAttemptResponse,
  RepairPatchSubmit,
  RepairReviewReject,
} from '../types/repair'

const request = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

/** 创建修复任务 */
export async function createRepairTask(
  data: RepairTaskCreate,
): Promise<RepairTask> {
  const response = await request.post<RepairTask>(
    '/v1/repair-tasks',
    data,
  )

  return response.data
}

/** 分页查询修复任务 */
export async function getRepairTasks(
  params: RepairTaskListParams = {},
): Promise<RepairTask[]> {
  const response = await request.get<RepairTask[]>(
    '/v1/repair-tasks',
    { params },
  )

  return response.data
}

/** 查询单个修复任务 */
export async function getRepairTask(
  repairTaskId: number,
): Promise<RepairTask> {
  const response = await request.get<RepairTask>(
    `/v1/repair-tasks/${repairTaskId}`,
  )

  return response.data
}

/** 更新修复任务 */
export async function updateRepairTask(
  repairTaskId: number,
  data: RepairTaskUpdate,
): Promise<RepairTask> {
  const response = await request.patch<RepairTask>(
    `/v1/repair-tasks/${repairTaskId}`,
    data,
  )

  return response.data
}

/** 删除修复任务 */
export async function deleteRepairTask(
  repairTaskId: number,
): Promise<void> {
  await request.delete(
    `/v1/repair-tasks/${repairTaskId}`,
  )
}

/** 启动自动修复工作流 */
export async function startRepairTask(
  repairTaskId: number,
): Promise<RepairAttemptResponse> {
  const response = await request.post<RepairAttemptResponse>(
    `/v1/repair-tasks/${repairTaskId}/start`,
    undefined,
    { timeout: 300000 },
  )

  return response.data
}

/** 提交一轮修复失败结果 */
export async function finishRepairTask(
  repairTaskId: number,
  data: RepairAttemptFinish,
): Promise<RepairAttemptResponse> {
  const response = await request.post<RepairAttemptResponse>(
    `/v1/repair-tasks/${repairTaskId}/finish`,
    data,
  )

  return response.data
}

/** 查询修复历史 */
export async function getRepairRecords(
  repairTaskId: number,
): Promise<RepairRecord[]> {
  const response = await request.get<RepairRecord[]>(
    `/v1/repair-tasks/${repairTaskId}/records`,
  )

  return response.data
}

/** 提交补丁进行人工审核 */
export async function submitRepairPatch(
  repairTaskId: number,
  data: RepairPatchSubmit,
): Promise<RepairAttemptResponse> {
  const response = await request.post<RepairAttemptResponse>(
    `/v1/repair-tasks/${repairTaskId}/submit-review`,
    data,
  )

  return response.data
}

/** 查询待审核补丁 */
export async function getPendingRepairReview(
  repairTaskId: number,
): Promise<RepairAttemptResponse> {
  const response = await request.get<RepairAttemptResponse>(
    `/v1/repair-tasks/${repairTaskId}/review`,
  )

  return response.data
}

/** 人工批准并应用补丁 */
export async function approveRepairPatch(
  repairTaskId: number,
): Promise<RepairAttemptResponse> {
  const response = await request.post<RepairAttemptResponse>(
    `/v1/repair-tasks/${repairTaskId}/approve`,
    undefined,
    { timeout: 300000 },
  )

  return response.data
}

/** 人工拒绝补丁 */
export async function rejectRepairPatch(
  repairTaskId: number,
  data: RepairReviewReject,
): Promise<RepairAttemptResponse> {
  const response = await request.post<RepairAttemptResponse>(
    `/v1/repair-tasks/${repairTaskId}/reject`,
    data,
  )

  return response.data
}
