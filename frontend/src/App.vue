
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import DependencyGraph from './components/DependencyGraph.vue'
import { getRepositoryDependencyGraph } from './api/dependency'
import type {
  DependencyNode,
  DependencyEdge,
  DependencyGraphResponse,
} from './types/dependency'

// 当前测试仓库
const repositoryId = 3

// 页面数据
const graphData = ref<DependencyGraphResponse | null>(null)
const loading = ref(false)
const errorMessage = ref('')

// 搜索与筛选
const searchQuery = ref('')
const selectedLayer = ref('all')

// 当前选中的节点或连线
const selectedNode = ref<DependencyNode | null>(null)
const selectedEdge = ref<DependencyEdge | null>(null)

// 获取仓库数据
async function loadGraph() {
  loading.value = true
  errorMessage.value = ''

  try {
    graphData.value =
      await getRepositoryDependencyGraph(repositoryId)

    selectedNode.value = null
    selectedEdge.value = null
  } catch (error) {
    errorMessage.value =
      error instanceof Error
        ? error.message
        : '获取仓库依赖数据失败'
  } finally {
    loading.value = false
  }
}

// 摘要数据
const summary = computed(() => graphData.value?.summary ?? null)

const allNodes = computed(() => graphData.value?.nodes ?? [])
const allEdges = computed(() => graphData.value?.edges ?? [])

// 模块分类
const availableLayers = computed(() =>
  Array.from(new Set(allNodes.value.map(node => node.layer))).sort(),
)

// 搜索和模块筛选
const filteredNodes = computed(() => {
  const keyword = searchQuery.value.trim().toLowerCase()

  return allNodes.value.filter(node => {
    const matchesSearch =
      !keyword ||
      node.label.toLowerCase().includes(keyword) ||
      node.id.toLowerCase().includes(keyword)

    const matchesLayer =
      selectedLayer.value === 'all' ||
      node.layer === selectedLayer.value

    return matchesSearch && matchesLayer
  })
})

// 只保留当前可见节点之间的依赖关系
const filteredEdges = computed(() => {
  const visibleIds = new Set(filteredNodes.value.map(node => node.id))

  return allEdges.value.filter(edge =>
    visibleIds.has(edge.source) &&
    visibleIds.has(edge.target),
  )
})

// 当前选中节点关联的文件
const selectedNodeConnections = computed(() => {
  const selected = selectedNode.value

  if (!selected) return []

  return allEdges.value
    .filter(edge =>
      edge.source === selected.id ||
      edge.target === selected.id,
    )
    .map(edge => ({
      direction:
        edge.source === selected.id ? '依赖于' : '被调用于',
      file:
        edge.source === selected.id ? edge.target : edge.source,
      calls: edge.call_count,
    }))
})

// 节点选择
function handleNodeSelect(node: DependencyNode | null) {
  selectedNode.value = node
  selectedEdge.value = null
}

// 连线选择
function handleEdgeSelect(edge: DependencyEdge | null) {
  selectedEdge.value = edge
  selectedNode.value = null
}

// 点击文件列表
function selectFile(node: DependencyNode) {
  handleNodeSelect(node)
}

// 格式化模块名称
function formatLayer(layer: string) {
  return layer.charAt(0).toUpperCase() + layer.slice(1)
}

// 页面加载时获取数据
onMounted(() => {
  void loadGraph()
})
</script>

<template>
  <div class="app-shell">
    <!-- 顶部导航 -->
    <header class="topbar">
      <div class="brand">
        <div class="brand-icon">CF</div>
        <div>
          <h1>CodeFix Agent</h1>
          <span>Repository Intelligence</span>
        </div>
      </div>

      <div class="topbar-actions">
        <div class="connection-status">
          <span
            class="status-dot"
            :class="{ online: graphData && !errorMessage }"
          ></span>
          {{ loading ? 'Loading...' : graphData ? 'Connected' : 'Disconnected' }}
        </div>

        <button
          class="refresh-button"
          :disabled="loading"
          @click="loadGraph"
        >
          {{ loading ? 'Loading...' : '↻ Refresh' }}
        </button>
      </div>
    </header>

    <main class="main-content">
      <!-- 页面标题 -->
      <section class="page-heading">
        <div>
          <div class="eyebrow">CODEBASE OVERVIEW</div>
          <h2>{{ graphData?.repository_name || 'Repository Dependency Graph' }}</h2>
          <p>
            Explore source files, function dependencies and repository architecture.
          </p>
        </div>

        <div class="repository-id">
          REPOSITORY
          <strong>#{{ repositoryId }}</strong>
        </div>
      </section>

      <!-- 错误提示 -->
      <div v-if="errorMessage" class="error-banner">
        <strong>数据加载失败</strong>
        <span>{{ errorMessage }}</span>
        <button @click="loadGraph">重试</button>
      </div>

      <!-- 加载状态 -->
      <div v-if="loading && !graphData" class="loading-state">
        正在分析仓库依赖关系...
      </div>

      <!-- 数据统计 -->
      <section v-if="summary" class="stats-grid">
        <article class="stat-card">
          <div class="stat-label">Python Files</div>
          <div class="stat-value">{{ summary.python_file_count }}</div>
          <div class="stat-description">Python source files</div>
        </article>

        <article class="stat-card">
          <div class="stat-label">Functions</div>
          <div class="stat-value">{{ summary.function_count }}</div>
          <div class="stat-description">Function definitions</div>
        </article>

        <article class="stat-card">
          <div class="stat-label">Classes</div>
          <div class="stat-value">{{ summary.class_count }}</div>
          <div class="stat-description">Class definitions</div>
        </article>

        <article class="stat-card">
          <div class="stat-label">Dependencies</div>
          <div class="stat-value">{{ summary.dependency_edge_count }}</div>
          <div class="stat-description">File dependency edges</div>
        </article>

        <article class="stat-card">
          <div class="stat-label">Call Sites</div>
          <div class="stat-value">{{ summary.call_site_count }}</div>
          <div class="stat-description">Function call locations</div>
        </article>

        <article class="stat-card">
          <div class="stat-label">Resolved Calls</div>
          <div class="stat-value">{{ summary.resolved_call_count }}</div>
          <div class="stat-description">Resolved function calls</div>
        </article>
      </section>

      <!-- 主工作区 -->
      <section class="workspace">

        <!-- 左侧文件列表 -->
        <aside class="panel file-panel">
          <div class="panel-heading">
            <div>
              <h3>Source Files</h3>
              <p>Repository structure</p>
            </div>
            <span class="count-badge">{{ filteredNodes.length }}</span>
          </div>

          <input
            v-model="searchQuery"
            class="search-input"
            placeholder="Search files..."
          />

          <select v-model="selectedLayer" class="layer-select">
            <option value="all">All modules</option>
            <option
              v-for="layer in availableLayers"
              :key="layer"
              :value="layer"
            >
              {{ formatLayer(layer) }}
            </option>
          </select>

          <div class="file-list">
            <button
              v-for="node in filteredNodes"
              :key="node.id"
              class="file-item"
              :class="{ active: selectedNode?.id === node.id }"
              @click="selectFile(node)"
            >
              <span class="file-dot" :class="node.layer"></span>

              <span class="file-info">
                <strong>{{ node.label }}</strong>
                <small>{{ node.id }}</small>
              </span>

              <span class="file-count">
                {{ node.function_count }}
              </span>
            </button>

            <div v-if="filteredNodes.length === 0" class="empty-list">
              No matching files
            </div>
          </div>
        </aside>

        <!-- 中央依赖图 -->
        <section class="panel graph-panel">
          <div class="panel-heading graph-heading">
            <div>
              <h3>Dependency Graph</h3>
              <p>Visualize relationships between source files</p>
            </div>

            <div class="graph-count">
              {{ filteredNodes.length }} nodes
              <span>·</span>
              {{ filteredEdges.length }} edges
            </div>
          </div>

          <div class="legend">
            <span><i class="api"></i> API</span>
            <span><i class="service"></i> Service</span>
            <span><i class="crud"></i> CRUD</span>
            <span><i class="model"></i> Model</span>
            <span><i class="test"></i> Test</span>
          </div>

          <DependencyGraph
            :nodes="filteredNodes"
            :edges="filteredEdges"
            @select-node="handleNodeSelect"
            @select-edge="handleEdgeSelect"
          />

          <div class="graph-footer">
            Drag nodes to rearrange · Scroll to zoom · Click to inspect
          </div>
        </section>

        <!-- 右侧详情 -->
        <aside class="panel detail-panel">
          <template v-if="selectedNode">
            <div class="panel-heading">
              <div>
                <h3>File Details</h3>
                <p>Selected source file</p>
              </div>
            </div>

            <div class="detail-content">
              <span class="detail-tag" :class="selectedNode.layer">
                {{ formatLayer(selectedNode.layer) }}
              </span>

              <h4>{{ selectedNode.label }}</h4>
              <p class="detail-path">{{ selectedNode.id }}</p>

              <div class="detail-stats">
                <div>
                  <span>Functions</span>
                  <strong>{{ selectedNode.function_count }}</strong>
                </div>
                <div>
                  <span>Classes</span>
                  <strong>{{ selectedNode.class_count }}</strong>
                </div>
                <div>
                  <span>Definitions</span>
                  <strong>{{ selectedNode.definition_count }}</strong>
                </div>
                <div>
                  <span>Incoming</span>
                  <strong>{{ selectedNode.incoming_dependency_count }}</strong>
                </div>
                <div>
                  <span>Outgoing</span>
                  <strong>{{ selectedNode.outgoing_dependency_count }}</strong>
                </div>
              </div>

              <div class="connection-section">
                <h4>Connected Files</h4>

                <div
                  v-for="connection in selectedNodeConnections"
                  :key="connection.file"
                  class="connection-item"
                >
                  <span>{{ connection.direction }}</span>
                  <strong>{{ connection.file.split('/').pop() }}</strong>
                  <small>{{ connection.calls }} calls</small>
                </div>

                <p
                  v-if="selectedNodeConnections.length === 0"
                  class="empty-detail"
                >
                  No file dependencies found.
                </p>
              </div>
            </div>
          </template>

          <template v-else-if="selectedEdge">
            <div class="panel-heading">
              <div>
                <h3>Dependency Details</h3>
                <p>Function call relationship</p>
              </div>
            </div>

            <div class="detail-content">
              <span class="detail-tag service">Dependency Edge</span>

              <h4>Source</h4>
              <p class="detail-path">{{ selectedEdge.source }}</p>

              <h4>Target</h4>
              <p class="detail-path">{{ selectedEdge.target }}</p>

              <div class="edge-total">
                <span>Call Count</span>
                <strong>{{ selectedEdge.call_count }}</strong>
              </div>

              <div class="connection-section">
                <h4>Function Calls</h4>

                <div
                  v-for="(call, index) in selectedEdge.calls"
                  :key="index"
                  class="call-item"
                >
                  <strong>{{ call.call_name }}</strong>
                  <span>{{ call.caller }} → {{ call.target }}</span>
                  <small>
                    Line {{ call.caller_lineno }}
                    · {{ call.resolution_method }}
                  </small>
                </div>
              </div>
            </div>
          </template>

          <div v-else class="detail-empty">
            <div class="detail-empty-icon">⌘</div>
            <h3>No Selection</h3>
            <p>
              Select a file node or dependency edge to inspect its details.
            </p>
          </div>
        </aside>

      </section>

      <footer class="page-footer">
        CodeFix Agent · Repository Dependency Analysis
      </footer>
    </main>
  </div>
</template>
