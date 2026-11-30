<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import {
  approveRepairPatch,
  createRepairTask,
  deleteRepairTask,
  getPendingRepairReview,
  getRepairRecords,
  getRepairTask,
  getRepairTasks,
  rejectRepairPatch,
  startRepairTask,
  updateRepairTask,
} from '../api/repair'

import { getRepositories } from '../api/dependency'

import type { Repository } from '../types/dependency'

import type {
  RepairPriority,
  RepairRecord,
  RepairTask,
  RepairTaskCreate,
  RepairTaskUpdate,
  RepairAttemptResponse,
} from '../types/repair'


const repositories = ref<Repository[]>([])
const tasks = ref<RepairTask[]>([])
const records = ref<RepairRecord[]>([])

const selectedTaskId = ref<number | null>(null)
const activeReview = ref<RepairAttemptResponse | null>(null)

const pageLoading = ref(false)
const creating = ref(false)
const savingTask = ref(false)
const busyTaskId = ref<number | null>(null)
const approving = ref(false)
const rejecting = ref(false)

const showCreateForm = ref(false)
const pageError = ref('')
const pageSuccess = ref('')

const statusFilter = ref('')
const searchKeyword = ref('')
const rejectReason = ref('')

const createForm = reactive({
  repository_id: 0,
  title: '',
  description: '',
  priority: 'medium' as RepairPriority,
  branch_name: '',
  base_commit: '',
})

const editForm = reactive({
  title: '',
  description: '',
  priority: 'medium' as RepairPriority,
})

const selectedTask = computed(() =>
  tasks.value.find(item => item.id === selectedTaskId.value) ?? null,
)

const selectedRepository = computed(() =>
  repositories.value.find(
    item => item.id === createForm.repository_id,
  ) ?? null,
)

const filteredTasks = computed(() => {
  const keyword = searchKeyword.value.trim().toLowerCase()

  return tasks.value.filter(task => {
    const matchesStatus =
      !statusFilter.value || task.status === statusFilter.value

    const matchesKeyword =
      !keyword ||
      task.title.toLowerCase().includes(keyword) ||
      task.description.toLowerCase().includes(keyword) ||
      String(task.id).includes(keyword)

    return matchesStatus && matchesKeyword
  })
})

const taskStats = computed(() => ({
  total: tasks.value.length,
  review: tasks.value.filter(
    item => item.status === 'awaiting_review',
  ).length,
  completed: tasks.value.filter(
    item => item.status === 'completed',
  ).length,
  failed: tasks.value.filter(
    item => item.status === 'failed',
  ).length,
}))

function clearMessages() {
  pageError.value = ''
  pageSuccess.value = ''
}

function getErrorMessage(error: unknown): string {
  if (
    typeof error === 'object' &&
    error !== null &&
    'response' in error
  ) {
    const response = (
      error as {
        response?: {
          data?: {
            detail?: unknown
          }
        }
      }
    ).response

    if (typeof response?.data?.detail === 'string') {
      return response.data.detail
    }
  }

  return error instanceof Error
    ? error.message
    : '操作失败，请稍后重试'
}

function updateTaskInList(task: RepairTask) {
  const index = tasks.value.findIndex(item => item.id === task.id)

  if (index >= 0) {
    tasks.value[index] = task
  } else {
    tasks.value.unshift(task)
  }
}

async function loadRepositories() {
  const data = await getRepositories()
  repositories.value = data

  if (!createForm.repository_id && data.length > 0) {
    const preferred =
      data.find(item => item.name === 'CodeFix-Agent') ?? data[0]

    createForm.repository_id = preferred.id
  }
}

async function refreshTasks() {
  tasks.value = await getRepairTasks({
    skip: 0,
    limit: 100,
  })

  if (
    selectedTaskId.value !== null &&
    !tasks.value.some(item => item.id === selectedTaskId.value)
  ) {
    selectedTaskId.value = null
  }

  if (selectedTaskId.value === null && tasks.value.length > 0) {
    selectedTaskId.value = tasks.value[0].id
  }
}

function syncEditForm(task: RepairTask) {
  editForm.title = task.title
  editForm.description = task.description
  editForm.priority = task.priority
}

async function loadTaskDetails(taskId: number) {
  const [task, history] = await Promise.all([
    getRepairTask(taskId),
    getRepairRecords(taskId),
  ])

  if (selectedTaskId.value !== taskId) {
    return
  }

  updateTaskInList(task)
  records.value = history
  syncEditForm(task)

  if (task.status === 'awaiting_review') {
    try {
      activeReview.value = await getPendingRepairReview(taskId)
    } catch {
      activeReview.value = null
    }
  } else {
    activeReview.value = null
  }
}

async function selectTask(taskId: number) {
  clearMessages()
  selectedTaskId.value = taskId
  records.value = []
  activeReview.value = null

  try {
    await loadTaskDetails(taskId)
  } catch (error) {
    pageError.value = getErrorMessage(error)
  }
}

async function initializePage() {
  pageLoading.value = true
  clearMessages()

  try {
    await Promise.all([
      loadRepositories(),
      refreshTasks(),
    ])

    if (selectedTaskId.value !== null) {
      await loadTaskDetails(selectedTaskId.value)
    }
  } catch (error) {
    pageError.value = getErrorMessage(error)
  } finally {
    pageLoading.value = false
  }
}

async function handleCreateTask() {
  clearMessages()

  if (!createForm.repository_id) {
    pageError.value = '请先选择一个代码仓库。'
    return
  }

  if (!createForm.title.trim()) {
    pageError.value = '请填写修复任务标题。'
    return
  }

  if (!createForm.description.trim()) {
    pageError.value = '请填写 Bug 描述。'
    return
  }

  creating.value = true

  try {
    const payload: RepairTaskCreate = {
      repository_id: createForm.repository_id,
      title: createForm.title.trim(),
      description: createForm.description.trim(),
      priority: createForm.priority,
      branch_name: createForm.branch_name.trim() || null,
      base_commit: createForm.base_commit.trim() || null,
    }

    const created = await createRepairTask(payload)

    updateTaskInList(created)
    selectedTaskId.value = created.id

    const repositoryId = createForm.repository_id

    Object.assign(createForm, {
      repository_id: repositoryId,
      title: '',
      description: '',
      priority: 'medium' as RepairPriority,
      branch_name: '',
      base_commit: '',
    })

    showCreateForm.value = false
    await loadTaskDetails(created.id)

    pageSuccess.value = `修复任务 #${created.id} 已创建。`
  } catch (error) {
    pageError.value = getErrorMessage(error)
  } finally {
    creating.value = false
  }
}

async function saveTaskChanges() {
  if (!selectedTask.value) return

  clearMessages()

  if (!editForm.title.trim() || !editForm.description.trim()) {
    pageError.value = '任务标题和 Bug 描述不能为空。'
    return
  }

  savingTask.value = true

  try {
    const payload: RepairTaskUpdate = {
      title: editForm.title.trim(),
      description: editForm.description.trim(),
      priority: editForm.priority,
    }

    const updated = await updateRepairTask(
      selectedTask.value.id,
      payload,
    )

    updateTaskInList(updated)
    pageSuccess.value = '修复任务信息已更新。'
  } catch (error) {
    pageError.value = getErrorMessage(error)
  } finally {
    savingTask.value = false
  }
}

function canStart(task: RepairTask): boolean {
  return ['pending', 'failed', 'rejected'].includes(task.status)
}

async function startTask(taskId: number) {
  clearMessages()

  if (busyTaskId.value !== null) return

  busyTaskId.value = taskId

  try {
    const result = await startRepairTask(taskId)

    updateTaskInList(result.task)
    await loadTaskDetails(taskId)

    if (result.task.status === 'awaiting_review') {
      pageSuccess.value =
        'AI 已完成诊断和补丁生成，请检查补丁后再批准应用。'
    } else {
      pageError.value =
        result.record.error_message ||
        result.task.error_message ||
        '本轮自动修复未能完成，请查看修复记录。'
    }
  } catch (error) {
    pageError.value = getErrorMessage(error)

    try {
      await loadTaskDetails(taskId)
    } catch {
      // 保留原始接口错误
    }
  } finally {
    busyTaskId.value = null
  }
}

async function approvePatch() {
  if (!selectedTask.value) return

  const taskId = selectedTask.value.id

  const confirmed = window.confirm(
    '批准后，系统将把补丁应用到本地仓库并自动执行 pytest。是否继续？',
  )

  if (!confirmed) return

  clearMessages()
  approving.value = true

  try {
    const result = await approveRepairPatch(taskId)

    updateTaskInList(result.task)
    await loadTaskDetails(taskId)

    if (result.task.status === 'completed') {
      pageSuccess.value =
        '补丁已成功应用，自动化测试全部通过，修复任务已完成。'
    } else {
      pageError.value =
        result.record.error_message ||
        result.task.error_message ||
        '补丁应用或自动化测试未能成功完成，请查看测试和回滚记录。'
    }
  } catch (error) {
    pageError.value = getErrorMessage(error)

    try {
      await loadTaskDetails(taskId)
    } catch {
      // 保留原始接口错误
    }
  } finally {
    approving.value = false
  }
}

async function rejectPatch() {
  if (!selectedTask.value) return

  if (!rejectReason.value.trim()) {
    pageError.value = '请填写拒绝原因。'
    return
  }

  const taskId = selectedTask.value.id
  clearMessages()
  rejecting.value = true

  try {
    const result = await rejectRepairPatch(taskId, {
      reason: rejectReason.value.trim(),
    })

    updateTaskInList(result.task)
    rejectReason.value = ''
    await loadTaskDetails(taskId)

    pageSuccess.value = '补丁已拒绝，拒绝原因已保存。'
  } catch (error) {
    pageError.value = getErrorMessage(error)
  } finally {
    rejecting.value = false
  }
}

async function removeTask(taskId: number) {
  const confirmed = window.confirm(
    `确定删除修复任务 #${taskId} 及其修复历史吗？此操作不可恢复。`,
  )

  if (!confirmed) return

  clearMessages()

  try {
    await deleteRepairTask(taskId)

    tasks.value = tasks.value.filter(item => item.id !== taskId)

    if (selectedTaskId.value === taskId) {
      selectedTaskId.value = null
      records.value = []
      activeReview.value = null

      if (tasks.value.length > 0) {
        await selectTask(tasks.value[0].id)
      }
    }

    pageSuccess.value = `修复任务 #${taskId} 已删除。`
  } catch (error) {
    pageError.value = getErrorMessage(error)
  }
}

function statusLabel(status: string): string {
  const labels: Record<string, string> = {
    pending: '待处理',
    running: 'AI 处理中',
    awaiting_review: '待人工审核',
    applying: '正在应用',
    completed: '已完成',
    failed: '修复失败',
    rejected: '已拒绝',
  }

  return labels[status] ?? status
}

function statusClass(status: string): string {
  return `status-${status.replace(/_/g, '-')}`
}

function priorityLabel(priority: string): string {
  const labels: Record<string, string> = {
    low: '低',
    medium: '中',
    high: '高',
  }

  return labels[priority] ?? priority
}

function testStatusLabel(status: string): string {
  const labels: Record<string, string> = {
    not_run: '未执行',
    passed: '通过',
    failed: '失败',
    timeout: '超时',
  }

  return labels[status] ?? status
}

function rollbackStatusLabel(status: string): string {
  const labels: Record<string, string> = {
    not_attempted: '未尝试',
    succeeded: '回滚成功',
    failed: '回滚失败',
    unknown: '结果未知',
  }

  return labels[status] ?? status
}

function formatDate(value: string | null | undefined): string {
  if (!value) return '—'

  const date = new Date(value)

  if (Number.isNaN(date.getTime())) {
    return value
  }

  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

onMounted(initializePage)
</script>

<template>
  <div class="repair-page">
    <section class="page-heading">
      <div>
        <div class="eyebrow">CODEFIX AGENT / AUTOMATED REPAIR</div>
        <h2>AI 智能修复</h2>
        <p>创建修复任务，查看 AI 诊断结果，审核补丁并执行自动化测试。</p>
      </div>

      <div class="heading-actions">
        <button
          class="button button-secondary"
          :disabled="pageLoading"
          @click="initializePage"
        >
          刷新数据
        </button>

        <button
          class="button button-primary"
          @click="showCreateForm = !showCreateForm"
        >
          {{ showCreateForm ? '收起表单' : '+ 新建修复任务' }}
        </button>
      </div>
    </section>

    <div v-if="pageError" class="message message-error">
      {{ pageError }}
      <button class="message-close" @click="pageError = ''">×</button>
    </div>

    <div v-if="pageSuccess" class="message message-success">
      {{ pageSuccess }}
      <button class="message-close" @click="pageSuccess = ''">×</button>
    </div>

    <section class="stats-grid">
      <div class="stat-card">
        <span class="stat-label">修复任务总数</span>
        <strong>{{ taskStats.total }}</strong>
        <span class="stat-note">当前加载的任务</span>
      </div>

      <div class="stat-card">
        <span class="stat-label">待人工审核</span>
        <strong class="stat-review">{{ taskStats.review }}</strong>
        <span class="stat-note">等待批准或拒绝</span>
      </div>

      <div class="stat-card">
        <span class="stat-label">修复成功</span>
        <strong class="stat-completed">{{ taskStats.completed }}</strong>
        <span class="stat-note">自动化测试通过</span>
      </div>

      <div class="stat-card">
        <span class="stat-label">修复失败</span>
        <strong class="stat-failed">{{ taskStats.failed }}</strong>
        <span class="stat-note">可查看失败和回滚记录</span>
      </div>
    </section>

    <section v-if="showCreateForm" class="panel create-panel">
      <div class="panel-heading">
        <div>
          <h3>创建修复任务</h3>
          <p>选择已接入的代码仓库，并描述需要修复的问题。</p>
        </div>
      </div>

      <form class="create-form" @submit.prevent="handleCreateTask">
        <div class="form-grid">
          <label class="form-field">
            <span>目标代码仓库 <b>*</b></span>
            <select
              v-model.number="createForm.repository_id"
              required
              :disabled="repositories.length === 0"
            >
              <option :value="0" disabled>请选择代码仓库</option>
              <option
                v-for="repository in repositories"
                :key="repository.id"
                :value="repository.id"
              >
                {{ repository.name }}（ID: {{ repository.id }}）
              </option>
            </select>
            <small v-if="selectedRepository">
              {{ selectedRepository.local_path || '尚未配置本地路径' }}
            </small>
          </label>

          <label class="form-field">
            <span>任务优先级</span>
            <select v-model="createForm.priority">
              <option value="low">低</option>
              <option value="medium">中</option>
              <option value="high">高</option>
            </select>
          </label>

          <label class="form-field form-field-full">
            <span>任务标题 <b>*</b></span>
            <input
              v-model="createForm.title"
              maxlength="255"
              placeholder="例如：修复用户登录接口的参数校验错误"
              required
            />
          </label>

          <label class="form-field form-field-full">
            <span>Bug 描述 <b>*</b></span>
            <textarea
              v-model="createForm.description"
              rows="5"
              placeholder="描述问题表现、预期行为、实际行为和复现条件。信息越具体，越有利于 AI 定位问题。"
              required
            />
          </label>

          <label class="form-field">
            <span>Git 分支（可选）</span>
            <input
              v-model="createForm.branch_name"
              placeholder="留空则使用仓库当前分支"
            />
          </label>

          <label class="form-field">
            <span>Base Commit（可选）</span>
            <input
              v-model="createForm.base_commit"
              maxlength="40"
              placeholder="留空则使用仓库当前 Commit"
            />
          </label>
        </div>

        <div
          v-if="repositories.length === 0"
          class="empty-repository"
        >
          当前没有可用的代码仓库，请先前往
          <RouterLink to="/repository-management">仓库管理</RouterLink>
          添加仓库。
        </div>

        <div class="form-actions">
          <button
            type="button"
            class="button button-secondary"
            @click="showCreateForm = false"
          >
            取消
          </button>

          <button
            type="submit"
            class="button button-primary"
            :disabled="creating || repositories.length === 0"
          >
            {{ creating ? '正在创建...' : '创建任务' }}
          </button>
        </div>
      </form>
    </section>

    <section class="workspace-grid">
      <div class="panel task-panel">
        <div class="panel-heading">
          <div>
            <h3>修复任务列表</h3>
            <p>{{ filteredTasks.length }} 个任务</p>
          </div>
        </div>

        <div class="task-filters">
          <input
            v-model="searchKeyword"
            placeholder="搜索任务标题或 ID"
          />

          <select v-model="statusFilter">
            <option value="">全部状态</option>
            <option value="pending">待处理</option>
            <option value="running">AI 处理中</option>
            <option value="awaiting_review">待人工审核</option>
            <option value="applying">正在应用</option>
            <option value="completed">已完成</option>
            <option value="failed">修复失败</option>
            <option value="rejected">已拒绝</option>
          </select>
        </div>

        <div v-if="pageLoading" class="empty-state">
          正在加载数据...
        </div>

        <div
          v-else-if="filteredTasks.length === 0"
          class="empty-state"
        >
          暂无修复任务。点击上方按钮创建第一个任务。
        </div>

        <div v-else class="task-list">
          <button
            v-for="task in filteredTasks"
            :key="task.id"
            class="task-item"
            :class="{ 'task-item-active': selectedTaskId === task.id }"
            @click="selectTask(task.id)"
          >
            <div class="task-item-top">
              <span class="task-id">#{{ task.id }}</span>
              <span
                class="status-badge"
                :class="statusClass(task.status)"
              >
                {{ statusLabel(task.status) }}
              </span>
            </div>

            <strong class="task-title">{{ task.title }}</strong>

            <p class="task-description">{{ task.description }}</p>

            <div class="task-item-bottom">
              <span>仓库 #{{ task.repository_id }}</span>
              <span>{{ formatDate(task.updated_at) }}</span>
            </div>
          </button>
        </div>
      </div>

      <div class="panel detail-panel">
        <template v-if="selectedTask">
          <div class="detail-heading">
            <div>
              <div class="detail-eyebrow">
                REPAIR TASK #{{ selectedTask.id }}
              </div>
              <h3>{{ selectedTask.title }}</h3>
              <div class="detail-meta">
                <span
                  class="status-badge"
                  :class="statusClass(selectedTask.status)"
                >
                  {{ statusLabel(selectedTask.status) }}
                </span>
                <span>优先级：{{ priorityLabel(selectedTask.priority) }}</span>
                <span>尝试次数：{{ selectedTask.attempt_count }}</span>
              </div>
            </div>

            <div class="detail-actions">
              <button
                v-if="canStart(selectedTask)"
                class="button button-primary"
                :disabled="busyTaskId !== null"
                @click="startTask(selectedTask.id)"
              >
                {{
                  busyTaskId === selectedTask.id
                    ? 'AI 正在处理中...'
                    : '启动 AI 修复'
                }}
              </button>

              <button
                class="button button-danger-outline"
                @click="removeTask(selectedTask.id)"
              >
                删除任务
              </button>
            </div>
          </div>

          <div v-if="selectedTask.error_message" class="task-error">
            <strong>任务信息</strong>
            <p>{{ selectedTask.error_message }}</p>
          </div>

          <section class="detail-section">
            <div class="section-title">
              <h4>任务信息</h4>
            </div>

            <div class="detail-info-grid">
              <div>
                <span>所属仓库</span>
                <strong>
                  {{
                    repositories.find(
                    item => item.id === selectedTask?.repository_id,
                    )?.name ?? `仓库 #${selectedTask?.repository_id ?? ''}`
                  }}
                </strong>
              </div>

              <div>
                <span>Git 分支</span>
                <strong>{{ selectedTask.branch_name || '运行时确定' }}</strong>
              </div>

              <div>
                <span>Base Commit</span>
                <strong class="hash-text">
                  {{ selectedTask.base_commit || '运行时确定' }}
                </strong>
              </div>

              <div>
                <span>创建时间</span>
                <strong>{{ formatDate(selectedTask.created_at) }}</strong>
              </div>

              <div>
                <span>开始时间</span>
                <strong>{{ formatDate(selectedTask.started_at) }}</strong>
              </div>

              <div>
                <span>完成时间</span>
                <strong>{{ formatDate(selectedTask.completed_at) }}</strong>
              </div>
            </div>
          </section>

          <section class="detail-section">
            <div class="section-title">
              <h4>编辑任务信息</h4>
            </div>

            <div class="edit-form">
              <label class="form-field">
                <span>任务标题</span>
                <input v-model="editForm.title" maxlength="255" />
              </label>

              <label class="form-field">
                <span>优先级</span>
                <select v-model="editForm.priority">
                  <option value="low">低</option>
                  <option value="medium">中</option>
                  <option value="high">高</option>
                </select>
              </label>

              <label class="form-field form-field-full">
                <span>Bug 描述</span>
                <textarea v-model="editForm.description" rows="3" />
              </label>

              <div class="edit-actions">
                <button
                  class="button button-secondary"
                  :disabled="savingTask"
                  @click="saveTaskChanges"
                >
                  {{ savingTask ? '保存中...' : '保存修改' }}
                </button>
              </div>
            </div>
          </section>

          <section
            v-if="selectedTask.status === 'awaiting_review'"
            class="detail-section review-section"
          >
            <div class="section-title">
              <div>
                <h4>人工审核</h4>
                <p>请检查 AI 生成的诊断和补丁，批准后才会修改本地源码。</p>
              </div>
              <span class="status-badge status-awaiting-review">
                等待审核
              </span>
            </div>

            <template v-if="activeReview">
              <div class="review-info">
                <div>
                  <span>目标文件</span>
                  <strong>{{ activeReview.record.target_file || '—' }}</strong>
                </div>

                <div>
                  <span>模型</span>
                  <strong>{{ activeReview.record.model_name || '—' }}</strong>
                </div>

                <div>
                  <span>源码 SHA-256</span>
                  <strong class="hash-text">
                    {{ activeReview.record.source_file_hash || '—' }}
                  </strong>
                </div>
              </div>

              <div class="review-block">
                <h5>Bug 诊断结果</h5>
                <pre class="text-content">{{ activeReview.record.diagnosis }}</pre>
              </div>

              <div class="review-block">
                <h5>根因分析</h5>
                <pre class="text-content">{{ activeReview.record.root_cause || '暂无根因分析' }}</pre>
              </div>

              <div class="review-block">
                <h5>待审核代码补丁</h5>
                <pre class="code-diff">{{ activeReview.record.patch_diff }}</pre>
              </div>

              <label class="form-field reject-field">
                <span>拒绝原因（拒绝补丁时填写）</span>
                <textarea
                  v-model="rejectReason"
                  rows="2"
                  maxlength="2000"
                  placeholder="请说明拒绝该补丁的原因"
                />
              </label>

              <div class="review-actions">
                <button
                  class="button button-danger"
                  :disabled="rejecting || approving"
                  @click="rejectPatch"
                >
                  {{ rejecting ? '提交中...' : '拒绝补丁' }}
                </button>

                <button
                  class="button button-primary"
                  :disabled="approving || rejecting"
                  @click="approvePatch"
                >
                  {{ approving ? '正在应用并测试...' : '批准并应用补丁' }}
                </button>
              </div>
            </template>

            <div v-else class="empty-state">
              正在获取待审核补丁，或暂时无法读取审核记录。
              <button
                class="text-button"
                @click="loadTaskDetails(selectedTask.id)"
              >
                重新加载
              </button>
            </div>
          </section>

          <section
            v-if="selectedTask.status === 'running' || selectedTask.status === 'applying'"
            class="detail-section processing-section"
          >
            <div class="processing-indicator"></div>
            <div>
              <strong>
                {{
                  selectedTask.status === 'running'
                    ? 'AI 正在执行诊断和补丁生成'
                    : '正在应用补丁并执行自动化测试'
                }}
              </strong>
              <p>请等待当前操作完成，不要重复启动同一任务。</p>
            </div>
          </section>

          <section class="detail-section">
            <div class="section-title">
              <div>
                <h4>修复历史</h4>
                <p>共 {{ records.length }} 轮修复记录</p>
              </div>

              <button
                class="text-button"
                @click="loadTaskDetails(selectedTask.id)"
              >
                刷新历史
              </button>
            </div>

            <div v-if="records.length === 0" class="empty-state">
              暂无修复记录。
            </div>

            <div v-else class="history-list">
              <article
                v-for="record in records"
                :key="record.id"
                class="history-item"
              >
                <div class="history-header">
                  <strong>第 {{ record.attempt_number }} 轮修复</strong>
                  <span>{{ formatDate(record.created_at) }}</span>
                </div>

                <div class="history-meta">
                  <span>模型：{{ record.model_name || '—' }}</span>
                  <span>
                    测试：
                    <b :class="`test-${record.test_status}`">
                      {{ testStatusLabel(record.test_status) }}
                    </b>
                  </span>
                  <span>
                    回滚：{{ rollbackStatusLabel(record.rollback_status) }}
                  </span>
                </div>

                <div v-if="record.target_file" class="history-file">
                  目标文件：{{ record.target_file }}
                </div>

                <details class="history-details">
                  <summary>查看本轮诊断与执行详情</summary>

                  <div class="history-content">
                    <h5>诊断结果</h5>
                    <pre class="text-content">{{ record.diagnosis }}</pre>

                    <h5>根因分析</h5>
                    <pre class="text-content">{{ record.root_cause || '—' }}</pre>

                    <h5>代码补丁</h5>
                    <pre class="code-diff">{{ record.patch_diff || '本轮没有生成补丁' }}</pre>

                    <h5>测试输出</h5>
                    <pre class="text-content">{{ record.test_output || '暂无测试输出' }}</pre>

                    <h5>回滚结果</h5>
                    <pre class="text-content">{{ record.rollback_message || '未执行自动回滚' }}</pre>

                    <h5>错误信息</h5>
                    <pre class="text-content">{{ record.error_message || '无' }}</pre>
                  </div>
                </details>
              </article>
            </div>
          </section>
        </template>

        <div v-else class="detail-empty">
          <div class="empty-icon">⌘</div>
          <h3>选择一个修复任务</h3>
          <p>从左侧列表选择任务，查看任务详情、审核补丁和修复历史。</p>
          <button
            class="button button-primary"
            @click="showCreateForm = true"
          >
            创建修复任务
          </button>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.repair-page {
  display: flex;
  flex-direction: column;
  gap: 20px;
  color: #e8f1ff;
}

.page-heading,
.heading-actions,
.panel-heading,
.detail-heading,
.detail-actions,
.section-title,
.form-actions,
.review-actions,
.edit-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.page-heading h2 {
  margin: 7px 0;
  font-size: 23px;
}

.page-heading p,
.panel-heading p,
.section-title p {
  margin: 5px 0 0;
  color: #91a5c0;
  font-size: 12px;
}

.eyebrow,
.detail-eyebrow {
  color: #7f9cc2;
  font-size: 10px;
  letter-spacing: 1.2px;
  font-weight: 700;
}

.button {
  min-height: 36px;
  padding: 8px 14px;
  border: 1px solid transparent;
  border-radius: 7px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: 0.2s;
}

.button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.button-primary {
  background: #3569dc;
  color: #fff;
}

.button-primary:hover:not(:disabled) {
  background: #477be9;
}

.button-secondary {
  background: #1b2b43;
  border-color: #344761;
  color: #c8d8ed;
}

.button-secondary:hover:not(:disabled) {
  background: #263b59;
}

.button-danger {
  background: #a83d4b;
  color: #fff;
}

.button-danger-outline {
  background: transparent;
  border-color: #85434e;
  color: #f09aa5;
}

.button-danger-outline:hover {
  background: #3a202c;
}

.message {
  position: relative;
  padding: 12px 40px 12px 14px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.6;
}

.message-error {
  background: #3a202c;
  border: 1px solid #81404e;
  color: #ffb7c0;
}

.message-success {
  background: #17372f;
  border: 1px solid #28644f;
  color: #9be2c1;
}

.message-close {
  position: absolute;
  top: 7px;
  right: 10px;
  border: 0;
  background: transparent;
  color: inherit;
  font-size: 18px;
  cursor: pointer;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.stat-card,
.panel {
  background: #101b2d;
  border: 1px solid #26374f;
  border-radius: 10px;
}

.stat-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 16px;
}

.stat-label,
.stat-note {
  color: #91a5c0;
  font-size: 11px;
}

.stat-card strong {
  font-size: 25px;
  color: #e8f1ff;
}

.stat-card .stat-review {
  color: #f1c46e;
}

.stat-card .stat-completed {
  color: #69d4a3;
}

.stat-card .stat-failed {
  color: #f08c98;
}

.panel {
  min-width: 0;
  padding: 18px;
}

.panel-heading {
  margin-bottom: 16px;
}

.panel-heading h3,
.detail-heading h3 {
  margin: 0;
  font-size: 16px;
}

.create-panel {
  padding: 20px;
}

.create-form,
.edit-form {
  display: flex;
  flex-direction: column;
  gap: 15px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.form-field {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 7px;
}

.form-field-full {
  grid-column: 1 / -1;
}

.form-field > span {
  color: #bdcde1;
  font-size: 12px;
  font-weight: 600;
}

.form-field b {
  color: #f08c98;
}

.form-field input,
.form-field select,
.form-field textarea,
.task-filters input,
.task-filters select {
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  padding: 10px 11px;
  border: 1px solid #344761;
  border-radius: 7px;
  outline: none;
  background: #0b1525;
  color: #e8f1ff;
  font: inherit;
  font-size: 12px;
}

.form-field input:focus,
.form-field select:focus,
.form-field textarea:focus,
.task-filters input:focus,
.task-filters select:focus {
  border-color: #5688ec;
}

.form-field textarea {
  resize: vertical;
  line-height: 1.6;
}

.form-field small {
  color: #8297b4;
  font-size: 10px;
  overflow-wrap: anywhere;
}

.form-actions {
  justify-content: flex-end;
}

.empty-repository {
  padding: 12px;
  border-radius: 7px;
  background: #1b2b43;
  color: #b9cbe2;
  font-size: 12px;
}

.empty-repository a {
  color: #8db8ff;
}

.workspace-grid {
  display: grid;
  grid-template-columns: minmax(280px, 340px) minmax(0, 1fr);
  align-items: start;
  gap: 16px;
}

.task-panel {
  position: sticky;
  top: 16px;
  max-height: calc(100vh - 32px);
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.task-filters {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 12px;
}

.task-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  overflow-y: auto;
}

.task-item {
  display: flex;
  flex-direction: column;
  gap: 9px;
  width: 100%;
  padding: 12px;
  border: 1px solid #2b3d56;
  border-radius: 8px;
  background: #132138;
  color: #e8f1ff;
  text-align: left;
  cursor: pointer;
}

.task-item:hover,
.task-item-active {
  border-color: #5688ec;
  background: #1a2d4a;
}

.task-item-top,
.task-item-bottom,
.history-header,
.history-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.task-id,
.task-item-bottom,
.history-header > span {
  color: #8297b4;
  font-size: 10px;
}

.task-title {
  font-size: 12px;
  line-height: 1.5;
}

.task-description {
  display: -webkit-box;
  overflow: hidden;
  margin: 0;
  color: #9fb1c9;
  font-size: 11px;
  line-height: 1.5;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.task-item-bottom {
  flex-wrap: wrap;
}

.status-badge {
  display: inline-flex;
  align-items: center;
  padding: 4px 8px;
  border-radius: 20px;
  background: #26374f;
  color: #c2d2e7;
  font-size: 10px;
  white-space: nowrap;
}

.status-pending {
  background: #29384b;
  color: #c1d0e2;
}

.status-running,
.status-applying {
  background: #243d65;
  color: #9dc2ff;
}

.status-awaiting-review {
  background: #514126;
  color: #f4d18b;
}

.status-completed {
  background: #1c493b;
  color: #8be0b8;
}

.status-failed {
  background: #512b36;
  color: #ffadb8;
}

.status-rejected {
  background: #44364f;
  color: #d1b4ed;
}

.detail-panel {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.detail-heading {
  align-items: flex-start;
  padding-bottom: 16px;
  border-bottom: 1px solid #293a52;
}

.detail-heading h3 {
  margin: 7px 0 10px;
  font-size: 18px;
  overflow-wrap: anywhere;
}

.detail-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  color: #91a5c0;
  font-size: 11px;
}

.detail-actions {
  justify-content: flex-end;
  flex-wrap: wrap;
}

.detail-section {
  display: flex;
  flex-direction: column;
  gap: 13px;
  padding-bottom: 17px;
  border-bottom: 1px solid #293a52;
}

.detail-section:last-child {
  padding-bottom: 0;
  border-bottom: 0;
}

.section-title {
  align-items: flex-start;
}

.section-title h4 {
  margin: 0;
  font-size: 14px;
}

.detail-info-grid,
.review-info {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 13px;
}

.detail-info-grid > div,
.review-info > div {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 5px;
}

.detail-info-grid span,
.review-info span {
  color: #8297b4;
  font-size: 10px;
}

.detail-info-grid strong,
.review-info strong {
  color: #dce8f7;
  font-size: 11px;
  font-weight: 500;
  overflow-wrap: anywhere;
}

.hash-text {
  word-break: break-all;
}

.task-error {
  padding: 12px;
  border: 1px solid #81404e;
  border-radius: 7px;
  background: #3a202c;
  color: #ffb7c0;
  font-size: 11px;
  line-height: 1.6;
}

.task-error p {
  margin: 5px 0 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.edit-actions {
  justify-content: flex-end;
}

.review-section {
  padding: 15px;
  border: 1px solid #66532e;
  border-radius: 9px;
  background: #211f1a;
}

.review-block {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.review-block h5,
.history-content h5 {
  margin: 0;
  color: #bdcde1;
  font-size: 11px;
}

.text-content,
.code-diff {
  max-height: 260px;
  overflow: auto;
  margin: 0;
  padding: 12px;
  border: 1px solid #2c405a;
  border-radius: 7px;
  background: #0a1423;
  color: #c9d8ea;
  font-family: Consolas, "Courier New", monospace;
  font-size: 11px;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.code-diff {
  max-height: 360px;
  color: #b7d6ff;
  white-space: pre;
  overflow-x: auto;
}

.reject-field {
  margin-top: 4px;
}

.review-actions {
  justify-content: flex-end;
}

.processing-section {
  flex-direction: row;
  align-items: center;
  padding: 14px;
  border: 1px solid #365b8b;
  border-radius: 8px;
  background: #172a45;
}

.processing-section strong {
  font-size: 12px;
}

.processing-section p {
  margin: 5px 0 0;
  color: #9fb5d2;
  font-size: 11px;
}

.processing-indicator {
  width: 9px;
  height: 9px;
  flex-shrink: 0;
  border-radius: 50%;
  background: #65a0ff;
  box-shadow: 0 0 0 5px #29466e;
}

.history-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.history-item {
  padding: 13px;
  border: 1px solid #2b3d56;
  border-radius: 8px;
  background: #132138;
}

.history-header strong {
  font-size: 12px;
}

.history-meta {
  justify-content: flex-start;
  flex-wrap: wrap;
  margin-top: 10px;
  color: #91a5c0;
  font-size: 10px;
}

.test-passed {
  color: #79d9aa;
}

.test-failed,
.test-timeout {
  color: #f19aa5;
}

.test-not_run {
  color: #aabbd0;
}

.history-file {
  margin-top: 9px;
  color: #9fb5d2;
  font-size: 10px;
  overflow-wrap: anywhere;
}

.history-details {
  margin-top: 12px;
  border-top: 1px solid #2b3d56;
  padding-top: 10px;
}

.history-details summary {
  color: #8db8ff;
  font-size: 11px;
  cursor: pointer;
}

.history-content {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
}

.text-button {
  border: 0;
  background: transparent;
  color: #8db8ff;
  font-size: 11px;
  cursor: pointer;
}

.empty-state {
  padding: 22px 10px;
  color: #8297b4;
  font-size: 11px;
  line-height: 1.6;
  text-align: center;
}

.detail-empty {
  display: flex;
  min-height: 420px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  text-align: center;
}

.detail-empty h3 {
  margin: 0;
  font-size: 16px;
}

.detail-empty p {
  max-width: 340px;
  margin: 0 0 8px;
  color: #91a5c0;
  font-size: 11px;
  line-height: 1.6;
}

.empty-icon {
  display: flex;
  width: 48px;
  height: 48px;
  align-items: center;
  justify-content: center;
  border-radius: 12px;
  background: #203d69;
  color: #9dc2ff;
  font-size: 24px;
}

@media (max-width: 1100px) {
  .workspace-grid {
    grid-template-columns: 280px minmax(0, 1fr);
  }

  .detail-heading {
    flex-direction: column;
  }

  .detail-actions {
    justify-content: flex-start;
  }
}

@media (max-width: 760px) {
  .page-heading {
    align-items: flex-start;
    flex-direction: column;
  }

  .heading-actions {
    width: 100%;
  }

  .stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .workspace-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .task-panel {
    position: static;
    max-height: 420px;
  }

  .form-grid,
  .detail-info-grid,
  .review-info {
    grid-template-columns: minmax(0, 1fr);
  }

  .detail-heading,
  .section-title {
    align-items: flex-start;
  }

  .review-actions {
    align-items: stretch;
    flex-direction: column-reverse;
  }

  .review-actions .button {
    width: 100%;
  }
}
</style>
