/**
 * 代码仓库信息
 */
export interface Repository {
  id: number
  name: string
  local_path?: string | null
  status?: string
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
