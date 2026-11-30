/**
 * 代码仓库信息
 */

export interface Repository {
  id: number
  name: string
  git_url: string | null
  local_path: string | null
  default_branch: string
  current_commit: string | null
  status: string
  created_at: string
  updated_at: string
}


/**
 * CodeFix Agent 依赖关系图数据类型
 */

export interface RepositorySummary {
  python_file_count: number
  node_count: number
  definition_count: number
  function_count: number
  class_count: number
  call_site_count: number
  resolved_call_count: number
  dependency_edge_count: number
  cross_file_call_count: number
  cycle_count: number
  parse_error_file_count: number
}

export interface DependencyNode {
  id: string
  label: string
  layer: string
  definition_count: number
  function_count: number
  class_count: number
  incoming_dependency_count: number
  outgoing_dependency_count: number
}

export interface DependencyCall {
  caller: string
  call_name: string
  caller_lineno: number
  target: string
  target_kind: string
  target_lineno: number
  resolution_method: string
}

export interface DependencyEdge {
  source: string
  target: string
  call_count: number
  calls: DependencyCall[]
}

export interface DependencyGraphResponse {
  repository_id: number
  repository_name: string
  summary: RepositorySummary
  nodes: DependencyNode[]
  edges: DependencyEdge[]
  cycles: unknown[]
}


/** 创建代码仓库的请求参数 */
export interface RepositoryCreate {
  name: string
  git_url?: string | null
  local_path?: string | null
  default_branch?: string
}

/** 修改代码仓库的请求参数 */
export interface RepositoryUpdate {
  name?: string
  git_url?: string | null
  local_path?: string | null
  default_branch?: string
}

/** 代码仓库索引结果 */
export interface IndexResult {
  repository_id: number
  scanned_count: number
  indexed_count: number
  new_file_count: number
  updated_file_count: number
  unchanged_file_count: number
  deleted_file_count: number
  python_file_count: number
  python_parse_success_count: number
  python_parse_error_count: number
  python_parse_skipped_count: number
}
