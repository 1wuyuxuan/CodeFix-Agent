
<script setup lang="ts">
import {
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from 'vue'

import cytoscape, {
  type Core,
  type ElementDefinition,
} from 'cytoscape'

import type {
  DependencyEdge,
  DependencyNode,
} from '../types/dependency'

// ================================
// 1. Props 和 Events
// ================================

const props = defineProps<{
  nodes: DependencyNode[]
  edges: DependencyEdge[]
}>()

const emit = defineEmits<{
  (event: 'select-node', node: DependencyNode | null): void
  (event: 'select-edge', edge: DependencyEdge | null): void
}>()

const container = ref<HTMLDivElement | null>(null)

let cy: Core | null = null

// ================================
// 2. 将后端数据转换为 Cytoscape 图元素
// ================================

function createElements(): ElementDefinition[] {
  const nodeElements: ElementDefinition[] = props.nodes.map(node => ({
    data: {
      id: node.id,
      label: node.label,
      layer: node.layer,
    },
    classes: node.layer,
  }))

  const edgeElements: ElementDefinition[] = props.edges.map(
    (edge, index) => ({
      data: {
        id: `edge-${index}`,
        source: edge.source,
        target: edge.target,
        callCount: edge.call_count,
        edgeIndex: index,
      },
      classes: 'dependency-edge',
    }),
  )

  return [...nodeElements, ...edgeElements]
}

// ================================
// 3. 清除当前选中状态
// ================================

function clearSelection() {
  if (cy) {
    cy.elements().unselect()
  }

  emit('select-node', null)
  emit('select-edge', null)

  console.log('[DependencyGraph] Selection cleared')
}

// ================================
// 4. 点击文件节点
// ================================

function handleNodeTap(event: cytoscape.EventObject) {
  const nodeElement = event.target
  const nodeId = nodeElement.id()

  const selectedNode = props.nodes.find(
    node => node.id === nodeId,
  )

  console.log('[DependencyGraph] Node clicked:', {
    nodeId,
    selectedNode,
  })

  if (!selectedNode) {
    console.warn(
      '[DependencyGraph] 未找到对应文件节点',
    )
    return
  }

  // 清除之前的节点和连线高亮
  cy?.elements().unselect()

  // 高亮当前节点
  nodeElement.select()

  // 只发送节点选择事件
  // 父组件会自动清除之前选中的连线
  emit('select-node', selectedNode)
}

// ================================
// 5. 点击依赖连线
// ================================

function handleEdgeTap(event: cytoscape.EventObject) {
  const edgeElement = event.target

  const edgeIndex = Number(
    edgeElement.data('edgeIndex'),
  )

  const selectedEdge = props.edges[edgeIndex]

  console.log('[DependencyGraph] Edge clicked:', {
    edgeIndex,
    source: edgeElement.data('source'),
    target: edgeElement.data('target'),
    callCount: edgeElement.data('callCount'),
    selectedEdge,
  })

  // 检查依赖关系数据
  if (
    !Number.isInteger(edgeIndex) ||
    edgeIndex < 0 ||
    !selectedEdge
  ) {
    console.warn(
      '[DependencyGraph] 未找到对应的依赖关系数据',
    )
    return
  }

  // 清除之前的节点和连线高亮
  cy?.elements().unselect()

  // 高亮当前连线
  edgeElement.select()

  // 只发送连线选择事件
  // 父组件会自动清除之前选中的节点
  emit('select-edge', selectedEdge)
}

// ================================
// 6. 绘制依赖关系图
// ================================

function renderGraph() {
  if (!cy) return

  // 清除旧元素
  cy.elements().remove()

  // 添加最新数据
  cy.add(createElements())

  // 清除旧选择状态
  clearSelection()

  if (props.nodes.length > 0) {
    // 自动布局
    cy.layout({
      name: 'cose',
      animate: false,
      padding: 40,
      nodeRepulsion: 7000,
      idealEdgeLength: 130,
      gravity: 0.25,
    }).run()

    // 自动调整图谱显示范围
    cy.fit(cy.elements(), 40)
  }

  console.log('[DependencyGraph] Graph rendered:', {
    nodes: props.nodes.length,
    edges: props.edges.length,
  })
}

// ================================
// 7. 初始化 Cytoscape
// ================================

onMounted(() => {
  if (!container.value) return

  cy = cytoscape({
    container: container.value,

    elements: [],

    minZoom: 0.2,
    maxZoom: 3,
    wheelSensitivity: 0.2,

    style: [

      // ----------------------------
      // 文件节点样式
      // ----------------------------

      {
        selector: 'node',

        style: {
          'background-color': '#64748b',

          'label': 'data(label)',

          'color': '#e2e8f0',
          'font-size': 10,
          'font-weight': 600,

          'text-valign': 'center',
          'text-halign': 'center',
          'text-wrap': 'wrap',
          'text-max-width': '110px',

          'width': 132,
          'height': 50,

          'shape': 'round-rectangle',

          'border-width': 1,
          'border-color': '#94a3b8',

          'z-index': 10,
        },
      },

      // ----------------------------
      // 依赖连线样式
      // ----------------------------

      {
        selector: 'edge',

        style: {
          // 连线宽度
          'width': 4,

          // 扩大点击区域
          'overlay-padding': 14,
          'overlay-opacity': 0,

          'line-color': '#64748b',

          'target-arrow-color': '#94a3b8',
          'target-arrow-shape': 'triangle',

          'curve-style': 'bezier',

          // 显示调用次数
          'label': 'data(callCount)',
          'font-size': 8,
          'color': '#94a3b8',

          'text-background-color': '#0f172a',
          'text-background-opacity': 1,
          'text-background-padding': '2px',

          'z-index': 1,
        },
      },

      // ----------------------------
      // 节点选中状态
      // ----------------------------

      {
        selector: 'node:selected',

        style: {
          'border-width': 3,
          'border-color': '#f8fafc',
          'background-opacity': 1,
        },
      },

      // ----------------------------
      // 连线选中状态
      // ----------------------------

      {
        selector: 'edge:selected',

        style: {
          'width': 6,
          'line-color': '#60a5fa',
          'target-arrow-color': '#60a5fa',

          'overlay-padding': 16,
          'overlay-opacity': 0.12,
          'overlay-color': '#60a5fa',

          'z-index': 20,
        },
      },

      // ----------------------------
      // 不同模块的颜色
      // ----------------------------

      {
        selector: 'node.api',
        style: {
          'background-color': '#2563eb',
        },
      },

      {
        selector: 'node.service',
        style: {
          'background-color': '#0d9488',
        },
      },

      {
        selector: 'node.crud',
        style: {
          'background-color': '#d97706',
        },
      },

      {
        selector: 'node.model',
        style: {
          'background-color': '#7c3aed',
        },
      },

      {
        selector: 'node.schema',
        style: {
          'background-color': '#64748b',
        },
      },

      {
        selector: 'node.database',
        style: {
          'background-color': '#475569',
        },
      },

      {
        selector: 'node.test',
        style: {
          'background-color': '#be185d',
        },
      },

      {
        selector: 'node.migration',
        style: {
          'background-color': '#92400e',
        },
      },

      {
        selector: 'node.app',
        style: {
          'background-color': '#4f46e5',
        },
      },
    ],

    layout: {
      name: 'cose',
      animate: false,
    },
  })

  // ==============================
  // 8. 注册交互事件
  // ==============================

  // 点击文件节点
  cy.on('tap', 'node', handleNodeTap)

  // 点击依赖连线
  cy.on('tap', 'edge', handleEdgeTap)

  // 点击图谱空白区域
  cy.on('tap', event => {
    if (event.target === cy) {
      console.log(
        '[DependencyGraph] Background clicked',
      )

      clearSelection()
    }
  })

  // 首次绘图
  renderGraph()
})

// ================================
// 9. 监听后端数据更新
// ================================

watch(
  () => [props.nodes, props.edges],
  () => {
    void nextTick(() => {
      renderGraph()
    })
  },
  {
    deep: true,
  },
)

// ================================
// 10. 组件销毁时释放资源
// ================================

onBeforeUnmount(() => {
  if (cy) {
    cy.destroy()
    cy = null
  }
})
</script>

<template>
  <div class="dependency-graph">

    <!-- Cytoscape 图谱容器 -->

    <div
      ref="container"
      class="graph-canvas"
    />

    <!-- 空数据提示 -->

    <div
      v-if="nodes.length === 0"
      class="graph-empty"
    >
      暂无依赖关系数据
    </div>

  </div>
</template>

<style scoped>
.dependency-graph {
  position: relative;
  width: 100%;
  height: 620px;
  min-height: 500px;
  overflow: hidden;

  border-radius: 12px;

  background: radial-gradient(
    circle at center,
    #162236 0%,
    #0b1220 75%
  );
}

.graph-canvas {
  width: 100%;
  height: 100%;
}

.graph-empty {
  position: absolute;
  inset: 0;

  display: flex;
  align-items: center;
  justify-content: center;

  color: #94a3b8;
  font-size: 14px;

  pointer-events: none;
}
</style>
