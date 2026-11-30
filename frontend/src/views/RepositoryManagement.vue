
<script setup lang="ts">
import { ref, computed, onMounted, nextTick } from 'vue'

import {
  getRepositories,
  getRepository,
  createRepository,
  updateRepository,
  deleteRepository,
  indexRepository,
} from '../api/dependency'

import type {
  Repository,
  RepositoryCreate,
  RepositoryUpdate,
  IndexResult,
} from '../types/dependency'

// ================================
// 1. 页面状态
// ================================

interface RepositoryForm {
  name: string
  git_url: string
  local_path: string
  default_branch: string
}

const repositories = ref<Repository[]>([])
const loading = ref(false)
const saving = ref(false)

const indexingId = ref<number | null>(null)
const deletingId = ref<number | null>(null)

const searchQuery = ref('')
const errorMessage = ref('')
const successMessage = ref('')

const showDialog = ref(false)
const editingRepository = ref<Repository | null>(null)

const selectedRepository = ref<Repository | null>(null)
const indexResult = ref<IndexResult | null>(null)
// 详情面板 DOM 引用
const detailPanel = ref<HTMLElement | null>(null)
// 索引结果面板 DOM 引用
const indexResultPanel = ref<HTMLElement | null>(null)

// 当前正在加载详情的仓库 ID
const detailsLoadingId = ref<number | null>(null)

const form = ref<RepositoryForm>(createEmptyForm())

function createEmptyForm(): RepositoryForm {
  return {
    name: '',
    git_url: '',
    local_path: '',
    default_branch: 'main',
  }
}

// ================================
// 2. 仓库统计
// ================================

const totalCount = computed(
  () => repositories.value.length,
)

const localCount = computed(
  () => repositories.value.filter(
    item => Boolean(item.local_path),
  ).length,
)

const gitCount = computed(
  () => repositories.value.filter(
    item => Boolean(item.git_url),
  ).length,
)

// ================================
// 3. 搜索和筛选
// ================================

const filteredRepositories = computed(() => {
  const keyword = searchQuery.value.trim().toLowerCase()

  if (!keyword) return repositories.value

  return repositories.value.filter(repository =>
    repository.name.toLowerCase().includes(keyword) ||
    (repository.local_path ?? '').toLowerCase().includes(keyword) ||
    (repository.git_url ?? '').toLowerCase().includes(keyword),
  )
})

// ================================
// 4. 获取仓库列表
// ================================

async function loadRepositories() {
  loading.value = true
  errorMessage.value = ''

  try {
    repositories.value = await getRepositories()
  } catch (error) {
    errorMessage.value =
      error instanceof Error
        ? error.message
        : 'Failed to load repositories'
  } finally {
    loading.value = false
  }
}

// ================================
// 5. 添加仓库
// ================================

function openCreateDialog() {
  editingRepository.value = null
  form.value = createEmptyForm()
  errorMessage.value = ''
  showDialog.value = true
}

// ================================
// 6. 编辑仓库
// ================================

function openEditDialog(repository: Repository) {
  editingRepository.value = repository

  form.value = {
    name: repository.name,
    git_url: repository.git_url ?? '',
    local_path: repository.local_path ?? '',
    default_branch: repository.default_branch,
  }

  errorMessage.value = ''
  showDialog.value = true
}

// ================================
// 7. 保存仓库
// ================================

async function saveRepository() {
  if (!form.value.name.trim()) {
    errorMessage.value = 'Repository name is required'
    return
  }

  saving.value = true
  errorMessage.value = ''

  const payload = {
    name: form.value.name.trim(),
    git_url: form.value.git_url.trim() || null,
    local_path: form.value.local_path.trim() || null,
    default_branch: form.value.default_branch.trim() || 'main',
  }

  try {
    if (editingRepository.value) {
      const data: RepositoryUpdate = payload

      await updateRepository(
        editingRepository.value.id,
        data,
      )

      successMessage.value = 'Repository updated successfully'
    } else {
      const data: RepositoryCreate = payload

      await createRepository(data)

      successMessage.value = 'Repository created successfully'
    }

    showDialog.value = false

    await loadRepositories()
  } catch (error) {
    errorMessage.value =
      error instanceof Error
        ? error.message
        : 'Failed to save repository'
  } finally {
    saving.value = false
  }
}

// ================================
// 8. 查看仓库详情
// ================================

async function showDetails(repositoryId: number) {
  errorMessage.value = ''
  detailsLoadingId.value = repositoryId

  try {
    // 获取仓库详情
    selectedRepository.value = await getRepository(
      repositoryId,
    )

    // 等待 Vue 完成页面更新
    await nextTick()

    // 自动滚动到详情区域
    detailPanel.value?.scrollIntoView({
      behavior: 'smooth',
      block: 'center',
    })

  } catch (error) {
    errorMessage.value =
      error instanceof Error
        ? error.message
        : 'Failed to load repository details'

  } finally {
    detailsLoadingId.value = null
  }
}

// ================================
// 9. 执行增量索引
// ================================

async function runIndex(repository: Repository) {
  if (!repository.local_path) {
    errorMessage.value =
      'Local path is not configured. Indexing is unavailable.'
    return
  }

  indexingId.value = repository.id
  errorMessage.value = ''
  successMessage.value = ''
  indexResult.value = null

  try {
    const result = await indexRepository(repository.id)

      indexResult.value = result

      successMessage.value = 'Repository indexing completed'

      // 更新仓库列表
      await loadRepositories()

      // 等待索引结果面板渲染
      await nextTick()

      // 自动滚动到索引结果
      indexResultPanel.value?.scrollIntoView({
        behavior: 'smooth',
        block: 'center',
      })
  } catch (error) {
    errorMessage.value =
      error instanceof Error
        ? error.message
        : 'Repository indexing failed'
  } finally {
    indexingId.value = null
  }
}

// ================================
// 10. 删除仓库
// ================================

async function removeRepository(repository: Repository) {
  const confirmed = window.confirm(
    `确定删除仓库「${repository.name}」的数据库记录吗？\n\n不会删除本地代码目录。`,
  )

  if (!confirmed) return

  deletingId.value = repository.id
  errorMessage.value = ''

  try {
    await deleteRepository(repository.id)

    if (selectedRepository.value?.id === repository.id) {
      selectedRepository.value = null
    }

    successMessage.value = 'Repository deleted successfully'

    await loadRepositories()
  } catch (error) {
    errorMessage.value =
      error instanceof Error
        ? error.message
        : 'Failed to delete repository'
  } finally {
    deletingId.value = null
  }
}

// ================================
// 11. 关闭弹窗和格式化时间
// ================================

function closeDialog() {
  showDialog.value = false
  editingRepository.value = null
}

function formatDate(value: string) {
  return new Date(value).toLocaleString()
}

onMounted(() => {
  void loadRepositories()
})
</script>

<template>
  <div class="repository-management">

    <!-- 页面标题 -->
    <header class="repo-header">
      <div>
        <div class="eyebrow">PROJECT WORKSPACE</div>
        <h1>Repository Management</h1>
        <p>Manage and index your code repositories.</p>
      </div>

      <button
        class="primary-button"
        @click="openCreateDialog"
      >
        + Add Repository
      </button>
    </header>

    <!-- 消息提示 -->
    <div v-if="errorMessage" class="notice error-notice">
      {{ errorMessage }}
    </div>

    <div v-if="successMessage" class="notice success-notice">
      {{ successMessage }}
    </div>

    <!-- 统计卡片 -->
    <section class="summary-grid">

      <article class="summary-card">
        <span>Total Repositories</span>
        <strong>{{ totalCount }}</strong>
        <small>Registered repositories</small>
      </article>

      <article class="summary-card">
        <span>Local Repositories</span>
        <strong>{{ localCount }}</strong>
        <small>Repositories with local paths</small>
      </article>

      <article class="summary-card">
        <span>Git Repositories</span>
        <strong>{{ gitCount }}</strong>
        <small>Repositories with Git URLs</small>
      </article>

    </section>

    <!-- 工具栏 -->
    <section class="repo-toolbar">
      <input
        v-model="searchQuery"
        type="text"
        placeholder="Search repositories..."
      />

      <button
        class="secondary-button"
        :disabled="loading"
        @click="loadRepositories"
      >
        {{ loading ? 'Loading...' : '↻ Refresh' }}
      </button>
    </section>

    <!-- 仓库列表 -->
    <section class="repository-section">

      <div class="section-heading">
        <div>
          <h2>Repositories</h2>
          <p>{{ filteredRepositories.length }} repositories found</p>
        </div>
      </div>

      <div v-if="loading" class="empty-state">
        Loading repositories...
      </div>

      <div
        v-else-if="filteredRepositories.length === 0"
        class="empty-state"
      >
        No repositories found.
      </div>

      <div v-else class="repository-grid">

        <article
          v-for="repository in filteredRepositories"
          :key="repository.id"
          class="repository-card"
        >

          <div class="repository-card-header">
            <div>
              <span class="repository-id">
                REPOSITORY #{{ repository.id }}
              </span>

              <h3>{{ repository.name }}</h3>
            </div>

            <span class="status-tag">
              {{ repository.status }}
            </span>
          </div>

          <div class="repository-info">

            <div>
              <span>Local Path</span>
              <p :title="repository.local_path ?? ''">
                {{ repository.local_path || 'Not configured' }}
              </p>
            </div>

            <div>
              <span>Git URL</span>
              <p :title="repository.git_url ?? ''">
                {{ repository.git_url || 'Not configured' }}
              </p>
            </div>

            <div>
              <span>Default Branch</span>
              <p>{{ repository.default_branch }}</p>
            </div>

            <div>
              <span>Current Commit</span>
              <p>
                {{ repository.current_commit?.slice(0, 10) || 'Not indexed' }}
              </p>
            </div>

          </div>

          <div class="repository-actions">

              <button
                class="secondary-button"
                :class="{
                  'is-selected': selectedRepository?.id === repository.id
                }"
                :disabled="detailsLoadingId !== null"
                @click="showDetails(repository.id)"
              >
                {{
                  detailsLoadingId === repository.id
                    ? 'Loading...'
                    : selectedRepository?.id === repository.id
                      ? 'Viewing'
                      : 'Details'
                }}
              </button>

            <button
              class="index-button"
              :disabled="!repository.local_path || indexingId === repository.id"
              :title="!repository.local_path ? 'Local path is required' : ''"
              @click="runIndex(repository)"
            >
              {{
                indexingId === repository.id
                  ? 'Indexing...'
                  : 'Index'
              }}
            </button>

            <button
              class="secondary-button"
              @click="openEditDialog(repository)"
            >
              Edit
            </button>

            <button
              class="danger-button"
              :disabled="deletingId === repository.id"
              @click="removeRepository(repository)"
            >
              {{ deletingId === repository.id ? 'Deleting...' : 'Delete' }}
            </button>

          </div>

        </article>

      </div>

    </section>

    <!-- 仓库详情 -->
      <section
        v-if="selectedRepository"
        :key="selectedRepository.id"
        ref="detailPanel"
        class="detail-panel detail-panel-highlight"
      >
      <div class="section-heading">
        <div>
          <h2>Repository Details</h2>
          <p>{{ selectedRepository.name }}</p>
        </div>

        <button
          class="secondary-button"
          @click="selectedRepository = null"
        >
          Close
        </button>
      </div>

      <div class="detail-grid">
        <div>
          <span>Repository ID</span>
          <strong>{{ selectedRepository.id }}</strong>
        </div>

        <div>
          <span>Default Branch</span>
          <strong>{{ selectedRepository.default_branch }}</strong>
        </div>

        <div>
          <span>Status</span>
          <strong>{{ selectedRepository.status }}</strong>
        </div>

        <div>
          <span>Current Commit</span>
          <strong>{{ selectedRepository.current_commit || 'None' }}</strong>
        </div>

        <div>
          <span>Created At</span>
          <strong>{{ formatDate(selectedRepository.created_at) }}</strong>
        </div>

        <div>
          <span>Updated At</span>
          <strong>{{ formatDate(selectedRepository.updated_at) }}</strong>
        </div>
      </div>
    </section>

    <!-- 索引结果 -->
      <section
        v-if="indexResult"
        ref="indexResultPanel"
        class="detail-panel detail-panel-highlight"
      >
      <div class="section-heading">
        <div>
          <h2>Indexing Results</h2>
          <p>Repository #{{ indexResult.repository_id }}</p>
        </div>
      </div>

      <div class="detail-grid">
        <div>
          <span>Scanned Files</span>
          <strong>{{ indexResult.scanned_count }}</strong>
        </div>

        <div>
          <span>Indexed Files</span>
          <strong>{{ indexResult.indexed_count }}</strong>
        </div>

        <div>
          <span>New Files</span>
          <strong>{{ indexResult.new_file_count }}</strong>
        </div>

        <div>
          <span>Updated Files</span>
          <strong>{{ indexResult.updated_file_count }}</strong>
        </div>

        <div>
          <span>Unchanged Files</span>
          <strong>{{ indexResult.unchanged_file_count }}</strong>
        </div>

        <div>
          <span>Deleted Files</span>
          <strong>{{ indexResult.deleted_file_count }}</strong>
        </div>

        <div>
          <span>Python Files</span>
          <strong>{{ indexResult.python_file_count }}</strong>
        </div>

        <div>
          <span>Parse Success</span>
          <strong>{{ indexResult.python_parse_success_count }}</strong>
        </div>

        <div>
          <span>Parse Errors</span>
          <strong>{{ indexResult.python_parse_error_count }}</strong>
        </div>
        <div class="result-item">
  <span>Parse Skipped</span>
  <strong>{{ indexResult.python_parse_skipped_count }}</strong>
</div>
      </div>
    </section>

    <!-- 添加和编辑弹窗 -->
    <div
      v-if="showDialog"
      class="modal-backdrop"
      @click.self="closeDialog"
    >
      <form
        class="repository-modal"
        @submit.prevent="saveRepository"
      >

        <div class="modal-header">
          <div>
            <h2>
              {{
                editingRepository
                  ? 'Edit Repository'
                  : 'Add Repository'
              }}
            </h2>

            <p>Configure your code repository.</p>
          </div>

          <button
            type="button"
            class="close-button"
            @click="closeDialog"
          >
            ×
          </button>
        </div>

        <label>
          Repository Name
          <input
            v-model="form.name"
            type="text"
            maxlength="255"
            placeholder="Enter repository name"
            required
          />
        </label>

        <label>
          Local Path
          <input
            v-model="form.local_path"
            type="text"
            maxlength="1024"
            placeholder="E:\study\projects\your-project"
          />
        </label>

        <label>
          Git URL
          <input
            v-model="form.git_url"
            type="text"
            placeholder="https://github.com/user/repository.git"
          />
        </label>

        <label>
          Default Branch
          <input
            v-model="form.default_branch"
            type="text"
            maxlength="100"
            placeholder="main"
            required
          />
        </label>

        <p v-if="errorMessage" class="modal-error">
          {{ errorMessage }}
        </p>

        <div class="modal-actions">
          <button
            type="button"
            class="secondary-button"
            @click="closeDialog"
          >
            Cancel
          </button>

          <button
            type="submit"
            class="primary-button"
            :disabled="saving"
          >
            {{ saving ? 'Saving...' : 'Save Repository' }}
          </button>
        </div>

      </form>
    </div>

  </div>
</template>

<style scoped>
.repository-management {
  width: 100%;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 24px;
  color: #e8f1ff;
}

.repo-header,
.section-heading,
.repository-card-header,
.repo-toolbar,
.repository-actions,
.modal-header,
.modal-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}

.repo-header h1 {
  margin: 8px 0;
  font-size: 26px;
}

.repo-header p,
.section-heading p {
  margin: 0;
  color: #94a3b8;
  font-size: 13px;
}

.eyebrow,
.repository-id {
  color: #60a5fa;
  font-size: 10px;
  letter-spacing: 1px;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

.summary-card,
.repository-card,
.detail-panel {
  background: #101c2e;
  border: 1px solid #263750;
  border-radius: 12px;
  padding: 20px;
}

.summary-card {
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.summary-card span,
.summary-card small,
.repository-info span,
.detail-grid span {
  color: #94a3b8;
  font-size: 12px;
}

.summary-card strong {
  font-size: 28px;
}

.repo-toolbar {
  justify-content: flex-start;
}

.repo-toolbar input {
  flex: 1;
  max-width: 420px;
}

.repository-management input {
  min-width: 0;
  padding: 11px 13px;
  color: #e8f1ff;
  background: #0d1727;
  border: 1px solid #30425b;
  border-radius: 8px;
  outline: none;
}

.repository-management input:focus {
  border-color: #3b82f6;
}

.repository-section {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.section-heading h2 {
  margin: 0 0 6px;
  font-size: 18px;
}

.repository-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.repository-card {
  min-width: 0;
}

.repository-card-header h3 {
  margin: 8px 0 0;
  font-size: 17px;
  overflow-wrap: anywhere;
}

.status-tag {
  padding: 5px 9px;
  border-radius: 20px;
  background: #173b31;
  color: #86efac;
  font-size: 11px;
}

.repository-info {
  display: grid;
  gap: 14px;
  margin: 22px 0;
}

.repository-info p {
  margin: 5px 0 0;
  color: #d5deeb;
  font-size: 12px;
  overflow-wrap: anywhere;
}

.repository-actions {
  flex-wrap: wrap;
  justify-content: flex-start;
  border-top: 1px solid #263750;
  padding-top: 15px;
}

/* 所有按钮的统一基础样式 */
.repository-management button {
  padding: 9px 13px;
  border-radius: 7px;
  cursor: pointer;
  font-size: 12px;

  transition:
    background-color 0.18s ease,
    border-color 0.18s ease,
    color 0.18s ease,
    box-shadow 0.18s ease,
    transform 0.18s ease,
    filter 0.18s ease;
}

.repository-management button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.primary-button {
  background: #2563eb;
  border: 1px solid #3b82f6;
  color: white;
}

.secondary-button {
  background: #1c2b41;
  border: 1px solid #34465f;
  color: #dce8f8;
}

.index-button {
  background: #174b3b;
  border: 1px solid #267858;
  color: #86efac;
}

.danger-button {
  background: #3d2029;
  border: 1px solid #713341;
  color: #fca5a5;
}

.notice {
  padding: 12px 15px;
  border-radius: 8px;
  font-size: 13px;
}

.error-notice,
.modal-error {
  color: #fca5a5;
  background: #3d2029;
}

.success-notice {
  color: #86efac;
  background: #173b31;
}

.empty-state {
  padding: 50px 20px;
  text-align: center;
  color: #94a3b8;
  background: #101c2e;
  border: 1px dashed #34465f;
  border-radius: 12px;
}

.detail-panel {
  display: flex;
  flex-direction: column;
  gap: 22px;
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 22px;
}

.detail-grid div {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.detail-grid strong {
  font-size: 13px;
  overflow-wrap: anywhere;
}

.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  justify-content: center;
  align-items: center;
  padding: 20px;
  background: rgba(0, 0, 0, 0.7);
  animation: modal-fade-in 0.2s ease-out;
}

.repository-modal {
  width: 100%;
  max-width: 520px;
  max-height: 90vh;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 25px;
  color: #e8f1ff;
  background: #142238;
  border: 1px solid #34465f;
  border-radius: 14px;
}

.modal-header h2 {
  margin: 0 0 6px;
  font-size: 20px;
}

.modal-header p {
  margin: 0;
  color: #94a3b8;
  font-size: 12px;
}

.close-button {
  color: #cbd5e1;
  background: transparent;
  border: none;
  font-size: 24px !important;
}

.repository-modal label {
  display: flex;
  flex-direction: column;
  gap: 8px;
  color: #cbd5e1;
  font-size: 12px;
}

.modal-error {
  padding: 10px;
  border-radius: 6px;
  font-size: 12px;
}

.modal-actions {
  justify-content: flex-end;
  padding-top: 10px;
}

@media (max-width: 900px) {
  .repository-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 650px) {
  .repo-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .summary-grid {
    grid-template-columns: 1fr;
  }

  .detail-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .repo-toolbar {
    align-items: stretch;
    flex-direction: column;
  }

  .repo-toolbar input {
    max-width: none;
  }
}


/* ================================
   统一按钮交互效果
================================ */

/* 鼠标悬停 */
.repository-management button:hover:not(:disabled) {
  filter: brightness(1.06);
  transform: translateY(-1px);
}

/* 点击按压 */
.repository-management button:active:not(:disabled) {
  filter: brightness(0.96);
  transform: translateY(0);
}

/* 键盘焦点 */
.repository-management button:focus-visible {
  outline: 2px solid rgba(125, 154, 190, 0.35);
  outline-offset: 2px;
}

/* 当前查看的仓库按钮 */
.secondary-button.is-selected {
  background: #1b3048;
  border-color: #405673;
  color: #e4edf8;
  box-shadow: 0 0 0 1px rgba(91, 119, 151, 0.10);
}

/* 详情面板高亮 */
.detail-panel-highlight {
  border-color: #354b65;
  box-shadow: 0 0 0 1px rgba(83, 108, 137, 0.10);
  scroll-margin-top: 24px;
  animation: detail-panel-in 0.35s ease-out;
}

/* 详情面板进入动画 */
@keyframes detail-panel-in {
  from {
    opacity: 0;
    transform: translateY(12px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes modal-fade-in {
  from {
    opacity: 0;
  }

  to {
    opacity: 1;
  }
}

.repository-modal {
  animation: modal-slide-in 0.25s ease-out;
}

@keyframes modal-slide-in {
  from {
    opacity: 0;
    transform: translateY(10px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>
