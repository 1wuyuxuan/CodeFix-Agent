import axios from 'axios'
import type {
  Repository,
  DependencyGraphResponse,
  RepositoryCreate,
  RepositoryUpdate,
  IndexResult,
} from '../types/dependency'

// 创建 Axios 实例
const request = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

// 获取仓库列表
export async function getRepositories(): Promise<Repository[]> {
  const response = await request.get<Repository[]>(
    '/v1/repositories',
  )

  return response.data
}

// 获取仓库依赖关系图
export async function getRepositoryDependencyGraph(
  repositoryId: number,
): Promise<DependencyGraphResponse> {
  const response = await request.get<DependencyGraphResponse>(
    `/v1/repositories/${repositoryId}/dependency-graph`,
  )

  return response.data
}


/** 创建代码仓库 */
export async function createRepository(
  data: RepositoryCreate,
): Promise<Repository> {
  const response = await request.post<Repository>(
    '/v1/repositories',
    data,
  )

  return response.data
}

/** 获取仓库详情 */
export async function getRepository(
  repositoryId: number,
): Promise<Repository> {
  const response = await request.get<Repository>(
    `/v1/repositories/${repositoryId}`,
  )

  return response.data
}

/** 修改代码仓库 */
export async function updateRepository(
  repositoryId: number,
  data: RepositoryUpdate,
): Promise<Repository> {
  const response = await request.patch<Repository>(
    `/v1/repositories/${repositoryId}`,
    data,
  )

  return response.data
}

/** 删除代码仓库记录 */
export async function deleteRepository(
  repositoryId: number,
): Promise<void> {
  await request.delete(
    `/v1/repositories/${repositoryId}`,
  )
}

/** 执行仓库增量索引 */
export async function indexRepository(
  repositoryId: number,
): Promise<IndexResult> {
  const response = await request.post<IndexResult>(
    `/v1/repositories/${repositoryId}/index`,
    undefined,
    { timeout: 120000 },
  )

  return response.data
}
