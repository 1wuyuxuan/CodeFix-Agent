
import axios from 'axios'
import type { DependencyGraphResponse } from '../types/dependency'

// 创建 Axios 实例
const request = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

// 获取仓库依赖关系图
export async function getRepositoryDependencyGraph(
  repositoryId: number,
): Promise<DependencyGraphResponse> {
  const response = await request.get<DependencyGraphResponse>(
    `/v1/repositories/${repositoryId}/dependency-graph`,
  )

  return response.data
}
