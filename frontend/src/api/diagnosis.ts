
import axios from 'axios'

import type {
  DiagnosisResponse,
  ProblemDiagnosisRequest,
  ProblemDiagnosisResponse,
} from '../types/diagnosis'

const request = axios.create({
  baseURL: '/api',
  timeout: 300000,
})

/** 对整个代码仓库进行 AI 诊断 */
export async function diagnoseRepository(
  repositoryId: number,
): Promise<DiagnosisResponse> {
  const response = await request.post<DiagnosisResponse>(
    `/v1/repositories/${repositoryId}/diagnose`,
  )

  return response.data
}

/** 根据用户描述的问题进行定向诊断 */
export async function diagnoseProblem(
  repositoryId: number,
  data: ProblemDiagnosisRequest,
): Promise<ProblemDiagnosisResponse> {
  const response = await request.post<ProblemDiagnosisResponse>(
    `/v1/repositories/${repositoryId}/diagnose/problem`,
    data,
  )

  return response.data
}
