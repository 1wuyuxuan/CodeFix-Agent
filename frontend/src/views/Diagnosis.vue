
<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import axios from 'axios'

import {
  getRepositories,
} from '../api/dependency'

import {
  diagnoseRepository,
  diagnoseProblem,
} from '../api/diagnosis'

import type {
  Repository,
} from '../types/dependency'

import type {
  BugSeverity,
  ValidationStatus,
  DiagnosisResponse,
  ProblemContextResponse,
} from '../types/diagnosis'

// ==============================
// 1. 页面基础状态
// ==============================

const repositories = ref<Repository[]>([])
const selectedRepositoryId = ref<number | null>(null)

const repositoriesLoading = ref(false)
const loading = ref(false)

const errorMessage = ref('')

// 诊断模式
const diagnosisMode = ref<'repository' | 'problem'>(
  'repository',
)

// 用户输入的问题
const problemDescription = ref('')

// 诊断结果
const result = ref<DiagnosisResponse | null>(null)

// 定向诊断的检索上下文
const problemContext = ref<ProblemContextResponse | null>(
  null,
)

// ==============================
// 2. 计算属性
// ==============================

const findings = computed(
  () => result.value?.diagnosis.findings ?? [],
)

const totalFindings = computed(
  () => findings.value.length,
)

const verifiedCount = computed(
  () => findings.value.filter(
    item => item.validation_status === 'verified',
  ).length,
)

const repairEligibleCount = computed(
  () => findings.value.filter(
    item => item.repair_eligible,
  ).length,
)

const highSeverityCount = computed(
  () => findings.value.filter(
    item =>
      item.severity === 'critical' ||
      item.severity === 'high',
  ).length,
)

const canDiagnose = computed(() => {
  if (
    selectedRepositoryId.value === null ||
    loading.value ||
    repositoriesLoading.value
  ) {
    return false
  }

  if (diagnosisMode.value === 'problem') {
    return problemDescription.value.trim().length > 0
  }

  return true
})

// ==============================
// 3. 获取仓库列表
// ==============================

async function loadRepositories() {
  repositoriesLoading.value = true
  errorMessage.value = ''

  try {
    const data = await getRepositories()

    repositories.value = data

    if (data.length === 0) {
      selectedRepositoryId.value = null
      errorMessage.value =
        '当前没有可用的代码仓库，请先添加仓库。'

      return
    }

    // 优先选择 CodeFix-Agent
    const defaultRepository =
      data.find(item => item.name === 'CodeFix-Agent')
      ?? data[0]

    selectedRepositoryId.value = defaultRepository.id

  } catch (error) {
    repositories.value = []
    selectedRepositoryId.value = null

    errorMessage.value = getErrorMessage(error)

  } finally {
    repositoriesLoading.value = false
  }
}

// ==============================
// 4. 错误信息处理
// ==============================

function getErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data as
      | { detail?: unknown }
      | undefined

    if (typeof data?.detail === 'string') {
      return data.detail
    }

    if (error.code === 'ECONNABORTED') {
      return '请求超时，请检查后端运行状态后重试。'
    }

    return error.message || '服务器请求失败'
  }

  if (error instanceof Error) {
    return error.message
  }

  return '发生未知错误，请稍后重试。'
}

// ==============================
// 5. 执行 AI 诊断
// ==============================

async function runDiagnosis() {
  const repositoryId = selectedRepositoryId.value

  if (repositoryId === null || !canDiagnose.value) {
    return
  }

  loading.value = true
  errorMessage.value = ''

  // 清除上一轮结果
  result.value = null
  problemContext.value = null

  try {
    if (diagnosisMode.value === 'repository') {
      // 整体仓库诊断
      const response = await diagnoseRepository(
        repositoryId,
      )

      result.value = response

    } else {
      // 根据用户描述进行定向诊断
      const response = await diagnoseProblem(
        repositoryId,
        {
          problem_description:
            problemDescription.value.trim(),
        },
      )

      result.value = response
      problemContext.value = response.problem_context
    }

  } catch (error) {
    errorMessage.value = getErrorMessage(error)

  } finally {
    loading.value = false
  }
}

// ==============================
// 6. 仓库切换
// ==============================

watch(selectedRepositoryId, () => {
  result.value = null
  problemContext.value = null
  errorMessage.value = ''
})

// 切换诊断模式时清除旧结果
watch(diagnosisMode, () => {
  result.value = null
  problemContext.value = null
  errorMessage.value = ''
})

// ==============================
// 7. 结果格式化
// ==============================

function severityLabel(severity: BugSeverity): string {
  const labels: Record<BugSeverity, string> = {
    critical: '严重',
    high: '高危',
    medium: '中危',
    low: '低危',
    info: '提示',
  }

  return labels[severity]
}

function validationLabel(
  status: ValidationStatus,
): string {
  const labels: Record<ValidationStatus, string> = {
    pending: '待验证',
    verified: '已验证',
    rejected: '已驳回',
    needs_review: '需要人工审核',
  }

  return labels[status]
}

function formatConfidence(value: number): string {
  return `${(value * 100).toFixed(1)}%`
}

function formatNumber(
  value: number | null,
): string {
  return value === null ? '—' : value.toLocaleString()
}

function formatLatency(
  value: number | null,
): string {
  if (value === null) return '—'

  return value >= 1000
    ? `${(value / 1000).toFixed(2)} s`
    : `${Math.round(value)} ms`
}


// ==============================
// 8. 页面初始化
// ==============================

onMounted(() => {
  void loadRepositories()
})
</script>

<template>
  <div class="diagnosis-page">

    <!-- 页面标题 -->
    <section class="page-heading">
      <div>
        <div class="eyebrow">AI CODE DIAGNOSIS</div>

        <h2>Bug Diagnosis</h2>

        <p>
          Analyze repository code and identify potential bugs
          with AI-powered diagnosis.
        </p>
      </div>

      <div class="header-status">
        <span
          class="status-dot"
          :class="{ online: result !== null }"
        ></span>

        {{ loading ? 'Analyzing...' : 'Diagnosis Workspace' }}
      </div>
    </section>

    <!-- 诊断配置 -->
    <section class="panel configuration-panel">

      <div class="panel-heading">
        <div>
          <h3>Diagnosis Configuration</h3>
          <p>Configure your repository and diagnosis mode</p>
        </div>
      </div>

      <!-- 仓库选择 -->
      <div class="repository-selector">
        <label for="diagnosis-repository">
          TARGET REPOSITORY
        </label>

        <select
          id="diagnosis-repository"
          v-model.number="selectedRepositoryId"
          :disabled="repositoriesLoading || loading"
        >
          <option :value="null" disabled>
            Select a repository
          </option>

          <option
            v-for="repository in repositories"
            :key="repository.id"
            :value="repository.id"
          >
            {{ repository.name }} (#{{ repository.id }})
          </option>
        </select>
      </div>

      <!-- 诊断模式 -->
      <div class="mode-selector">

        <button
          class="mode-card"
          :class="{ active: diagnosisMode === 'repository' }"
          :disabled="loading"
          @click="diagnosisMode = 'repository'"
        >
          <span class="mode-icon">⌕</span>

          <span class="mode-info">
            <strong>整体仓库诊断</strong>
            <small>
              Analyze the entire repository
            </small>
          </span>

          <span
            v-if="diagnosisMode === 'repository'"
            class="mode-check"
          >
            ✓
          </span>
        </button>

        <button
          class="mode-card"
          :class="{ active: diagnosisMode === 'problem' }"
          :disabled="loading"
          @click="diagnosisMode = 'problem'"
        >
          <span class="mode-icon">⌘</span>

          <span class="mode-info">
            <strong>定向问题诊断</strong>
            <small>
              Diagnose based on your bug description
            </small>
          </span>

          <span
            v-if="diagnosisMode === 'problem'"
            class="mode-check"
          >
            ✓
          </span>
        </button>

      </div>

      <!-- 问题描述 -->
      <div
        v-if="diagnosisMode === 'problem'"
        class="problem-input"
      >
        <label for="problem-description">
          BUG DESCRIPTION
        </label>

        <textarea
          id="problem-description"
          v-model="problemDescription"
          placeholder="Describe the bug, unexpected behavior or error message..."
          rows="5"
          :disabled="loading"
        ></textarea>

        <div class="input-hint">
          Describe the symptoms as clearly as possible.
        </div>
      </div>

      <!-- 执行按钮 -->
      <div class="action-row">

        <button
          class="diagnose-button"
          :disabled="!canDiagnose"
          @click="runDiagnosis"
        >
          <span v-if="loading" class="loading-spinner"></span>

          {{
            loading
              ? 'AI is analyzing...'
              : diagnosisMode === 'repository'
                ? 'Start Repository Diagnosis'
                : 'Start Problem Diagnosis'
          }}
        </button>

        <span class="action-hint">
          AI diagnosis may take several minutes.
        </span>

      </div>

    </section>

    <!-- 错误信息 -->
    <div
      v-if="errorMessage"
      class="error-banner"
    >
      <strong>Diagnosis Failed</strong>

      <span>{{ errorMessage }}</span>

      <button @click="runDiagnosis">
        Retry
      </button>
    </div>

    <!-- 加载状态 -->
    <section
      v-if="loading"
      class="loading-panel"
    >
      <div class="loading-spinner large"></div>

      <h3>AI is analyzing your code...</h3>

      <p>
        Please wait while the system examines repository
        structure and potential bugs.
      </p>

      <div class="loading-progress">
        <div></div>
      </div>
    </section>

    <!-- 诊断结果 -->
    <template v-if="result">

      <!-- 结果标题 -->
      <section class="result-heading">
        <div>
          <div class="eyebrow">DIAGNOSIS REPORT</div>

          <h3>Diagnosis Results</h3>

          <p>
            {{ result.repository_path }}
          </p>
        </div>

        <span class="result-badge">
          Analysis Completed
        </span>
      </section>

      <!-- 数据统计 -->
      <section class="stats-grid">

        <article class="stat-card">
          <span class="stat-label">Total Findings</span>
          <strong>{{ totalFindings }}</strong>
          <small>Potential bugs detected</small>
        </article>

        <article class="stat-card danger-card">
          <span class="stat-label">High Severity</span>
          <strong>{{ highSeverityCount }}</strong>
          <small>Critical and high severity</small>
        </article>

        <article class="stat-card success-card">
          <span class="stat-label">Verified</span>
          <strong>{{ verifiedCount }}</strong>
          <small>Verified findings</small>
        </article>

        <article class="stat-card eligible-card">
          <span class="stat-label">Repair Eligible</span>
          <strong>{{ repairEligibleCount }}</strong>
          <small>Eligible for repair workflow</small>
        </article>

      </section>

      <!-- 总体诊断 -->
      <section class="panel overview-panel">
        <div class="panel-heading">
          <div>
            <h3>Overall Assessment</h3>
            <p>AI diagnosis summary</p>
          </div>
        </div>

        <div class="assessment-content">
          {{ result.diagnosis.overall_assessment }}
        </div>

        <div class="summary-content">
          <strong>Diagnosis Summary</strong>

          <p>{{ result.diagnosis.summary }}</p>
        </div>
      </section>

      <!-- 定向诊断上下文 -->
      <section
        v-if="problemContext"
        class="panel context-panel"
      >
        <div class="panel-heading">
          <div>
            <h3>Problem Retrieval Context</h3>
            <p>Code retrieval based on your description</p>
          </div>
        </div>

        <div class="context-block">
          <strong>Problem Summary</strong>

          <p>
            {{ problemContext.problem_summary || problemContext.problem_description }}
          </p>
        </div>

        <div
          v-if="problemContext.search_terms.length"
          class="search-terms"
        >
          <strong>Search Terms</strong>

          <div class="tag-list">
            <span
              v-for="term in problemContext.search_terms"
              :key="term"
            >
              {{ term }}
            </span>
          </div>
        </div>
      </section>

      <!-- Bug 列表 -->
      <section class="panel findings-panel">

        <div class="panel-heading">
          <div>
            <h3>Detected Bugs</h3>
            <p>Detailed findings and suggested fixes</p>
          </div>

          <span class="count-badge">
            {{ totalFindings }} findings
          </span>
        </div>

        <div
          v-if="findings.length === 0"
          class="empty-findings"
        >
          <span>✓</span>
          <h3>No Bugs Found</h3>
          <p>
            The AI diagnosis did not identify any potential bugs.
          </p>
        </div>

        <div class="finding-list">

          <article
            v-for="(finding, index) in findings"
            :key="`${finding.file}:${finding.line ?? 0}:${index}`"
            class="finding-card"
          >

            <!-- Bug 标题 -->
            <div class="finding-header">

              <div class="finding-title">
                <span class="finding-index">
                  #{{ index + 1 }}
                </span>

                <h4>{{ finding.title }}</h4>
              </div>

              <div class="finding-badges">
                <span
                  class="severity-badge"
                  :class="finding.severity"
                >
                  {{ severityLabel(finding.severity) }}
                </span>

                <span
                  class="validation-badge"
                  :class="finding.validation_status"
                >
                  {{ validationLabel(finding.validation_status) }}
                </span>
              </div>

            </div>

            <!-- 基本信息 -->
            <div class="finding-meta">

              <span>
                TYPE: {{ finding.bug_type }}
              </span>

              <span>
                FILE: {{ finding.file }}
              </span>

              <span v-if="finding.line !== null">
                LINE: {{ finding.line }}
              </span>

            </div>

            <!-- 描述 -->
            <div class="finding-section">
              <strong>Description</strong>
              <p>{{ finding.description }}</p>
            </div>

            <!-- 代码证据 -->
            <div
              v-if="finding.evidence"
              class="finding-section"
            >
              <strong>Code Evidence</strong>

              <pre>{{ finding.evidence }}</pre>
            </div>

            <!-- 根本原因 -->
            <div
              v-if="finding.root_cause"
              class="finding-section"
            >
              <strong>Root Cause</strong>

              <p>{{ finding.root_cause }}</p>
            </div>

            <!-- 修复建议 -->
            <div
              v-if="finding.suggested_fix"
              class="finding-section fix-section"
            >
              <strong>Suggested Fix</strong>

              <p>{{ finding.suggested_fix }}</p>
            </div>

            <!-- 验证信息 -->
            <div class="finding-footer">

              <div class="confidence">
                <span>Confidence</span>

                <strong>
                  {{ formatConfidence(finding.confidence) }}
                </strong>

                <div class="confidence-track">
                  <div
                    :style="{
                      width: `${finding.confidence * 100}%`,
                    }"
                  ></div>
                </div>
              </div>

              <div class="repair-status">
                <span>Repair Eligibility</span>

                <strong
                  :class="{
                    eligible: finding.repair_eligible,
                    ineligible: !finding.repair_eligible,
                  }"
                >
                  {{
                    finding.repair_eligible
                      ? 'Eligible'
                      : 'Not Eligible'
                  }}
                </strong>
              </div>

            </div>

            <!-- 验证消息 -->
            <div
              v-if="finding.validation_messages.length"
              class="validation-messages"
            >
              <strong>Validation Messages</strong>

              <ul>
                <li
                  v-for="(message, messageIndex) in finding.validation_messages"
                  :key="messageIndex"
                >
                  {{ message }}
                </li>
              </ul>
            </div>

          </article>

        </div>
      </section>

      <!-- 测试建议 -->
      <section
        v-if="result.diagnosis.test_recommendations.length"
        class="panel recommendations-panel"
      >
        <div class="panel-heading">
          <div>
            <h3>Test Recommendations</h3>
            <p>Suggested tests for further verification</p>
          </div>
        </div>

        <ul class="recommendation-list">
          <li
            v-for="(item, index) in result.diagnosis.test_recommendations"
            :key="index"
          >
            <span>{{ index + 1 }}</span>
            {{ item }}
          </li>
        </ul>
      </section>

      <!-- LLM 调用信息 -->
      <section class="panel llm-panel">

        <div class="panel-heading">
          <div>
            <h3>LLM Execution Metadata</h3>
            <p>Model and token usage information</p>
          </div>
        </div>

        <div class="llm-grid">

          <div>
            <span>Model</span>
            <strong>{{ result.llm_metadata.model }}</strong>
          </div>

          <div>
            <span>Prompt Tokens</span>
            <strong>
              {{ formatNumber(result.llm_metadata.prompt_tokens) }}
            </strong>
          </div>

          <div>
            <span>Completion Tokens</span>
            <strong>
              {{ formatNumber(result.llm_metadata.completion_tokens) }}
            </strong>
          </div>

          <div>
            <span>Total Tokens</span>
            <strong>
              {{ formatNumber(result.llm_metadata.total_tokens) }}
            </strong>
          </div>

          <div>
            <span>Latency</span>
            <strong>
              {{ formatLatency(result.llm_metadata.latency_ms) }}
            </strong>
          </div>

          <div>
            <span>Finish Reason</span>
            <strong>
              {{ result.llm_metadata.finish_reason || '—' }}
            </strong>
          </div>

        </div>

        <details class="raw-response">
          <summary>View Raw LLM Response</summary>

          <pre>{{ result.raw_llm_response }}</pre>
        </details>

      </section>

    </template>

    <!-- 初始空状态 -->
    <section
      v-else-if="!loading && !errorMessage"
      class="empty-state"
    >
      <div class="empty-icon">⌕</div>

      <h3>Ready for AI Diagnosis</h3>

      <p>
        Select a repository and choose a diagnosis mode
        to start analyzing your code.
      </p>
    </section>

    <!-- 页面底部 -->
    <footer class="page-footer">
      CodeFix Agent · AI Bug Diagnosis
    </footer>

  </div>
</template>

<style scoped>
.diagnosis-page {
  display: flex;
  flex-direction: column;
  gap: 22px;
  color: #e8f1ff;
  min-width: 0;
}

.page-heading,
.result-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 20px;
}

.eyebrow {
  color: #7298d0;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 1.4px;
}

.page-heading h2,
.result-heading h3 {
  margin: 8px 0;
  font-size: 23px;
}

.page-heading p,
.result-heading p {
  color: #879bb6;
  font-size: 12px;
  margin: 0;
  overflow-wrap: anywhere;
}

.header-status {
  display: flex;
  align-items: center;
  gap: 9px;
  color: #a7bad3;
  font-size: 12px;
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #718096;
}

.status-dot.online {
  background: #35c98b;
}

.panel {
  background: #101b2d;
  border: 1px solid #263750;
  border-radius: 11px;
  padding: 22px;
  min-width: 0;
}

.panel-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 15px;
  margin-bottom: 22px;
}

.panel-heading h3 {
  margin: 0;
  font-size: 15px;
}

.panel-heading p {
  margin: 6px 0 0;
  color: #8297b4;
  font-size: 11px;
}

.repository-selector {
  display: flex;
  flex-direction: column;
  gap: 9px;
  margin-bottom: 22px;
}

.repository-selector label,
.problem-input label {
  color: #8297b4;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 1px;
}

.repository-selector select,
.problem-input textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 12px 14px;
  color: #e8f1ff;
  background: #0b1525;
  border: 1px solid #30435e;
  border-radius: 7px;
  outline: none;
  font: inherit;
  font-size: 12px;
}

.repository-selector select:focus,
.problem-input textarea:focus {
  border-color: #4b83e7;
}

.repository-selector select:disabled,
.problem-input textarea:disabled {
  opacity: 0.6;
}

.repository-selector option {
  background: #101b2d;
}

.mode-selector {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.mode-card {
  display: flex;
  align-items: center;
  gap: 13px;
  padding: 17px;
  text-align: left;
  color: #a9bad1;
  background: #0c1728;
  border: 1px solid #293b55;
  border-radius: 8px;
  cursor: pointer;
  transition: 0.2s;
  min-width: 0;
}

.mode-card:hover:not(:disabled) {
  border-color: #527dc4;
}

.mode-card.active {
  background: #172b49;
  border-color: #4c80d7;
}

.mode-card:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.mode-icon {
  color: #78aaff;
  font-size: 25px;
}

.mode-info {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.mode-info strong {
  color: #e8f1ff;
  font-size: 13px;
}

.mode-info small {
  color: #8297b4;
  font-size: 10px;
}

.mode-check {
  margin-left: auto;
  color: #71a8ff;
}

.problem-input {
  display: flex;
  flex-direction: column;
  gap: 9px;
  margin-top: 22px;
}

.problem-input textarea {
  resize: vertical;
  line-height: 1.7;
}

.input-hint,
.action-hint {
  color: #7187a5;
  font-size: 10px;
}

.action-row {
  display: flex;
  align-items: center;
  gap: 15px;
  flex-wrap: wrap;
  margin-top: 23px;
}

.diagnose-button {
  padding: 12px 20px;
  border: none;
  border-radius: 7px;
  background: #3569dc;
  color: white;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 9px;
  transition: 0.2s;
}

.diagnose-button:hover:not(:disabled) {
  background: #477de9;
}

.diagnose-button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.loading-spinner {
  width: 14px;
  height: 14px;
  border: 2px solid #91b5ff;
  border-top-color: transparent;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

.loading-spinner.large {
  width: 32px;
  height: 32px;
  border-width: 3px;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.error-banner {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 15px;
  background: #351d29;
  border: 1px solid #754052;
  border-radius: 8px;
  color: #ffc1ce;
  font-size: 12px;
}

.error-banner span {
  flex: 1;
  overflow-wrap: anywhere;
}

.error-banner button {
  background: transparent;
  border: 1px solid #9a5369;
  color: #ffc1ce;
  border-radius: 5px;
  padding: 6px 12px;
  cursor: pointer;
}

.loading-panel {
  padding: 45px 20px;
  background: #101b2d;
  border: 1px solid #263750;
  border-radius: 10px;
  text-align: center;
}

.loading-panel .loading-spinner {
  margin: 0 auto 18px;
}

.loading-panel h3 {
  font-size: 15px;
}

.loading-panel p {
  color: #8297b4;
  font-size: 12px;
}

.loading-progress {
  height: 4px;
  max-width: 360px;
  margin: 22px auto 0;
  background: #263750;
  border-radius: 10px;
  overflow: hidden;
}


.loading-progress div {
  width: 0;
  height: 100%;
  background: #4b83e7;
  border-radius: 10px;
  animation: progress 12s ease-out forwards;
}

@keyframes progress {
  to {
    width: 90%;
  }
}


.result-badge {
  color: #64d8a1;
  background: #15352e;
  border: 1px solid #28604b;
  border-radius: 20px;
  padding: 7px 12px;
  font-size: 10px;
  white-space: nowrap;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.stat-card {
  display: flex;
  flex-direction: column;
  gap: 9px;
  padding: 18px;
  background: #101b2d;
  border: 1px solid #263750;
  border-radius: 9px;
}

.stat-label {
  color: #8297b4;
  font-size: 11px;
}

.stat-card strong {
  font-size: 27px;
}

.stat-card small {
  color: #7187a5;
  font-size: 10px;
}

.danger-card strong {
  color: #ff7889;
}

.success-card strong {
  color: #62d5a0;
}

.eligible-card strong {
  color: #7caaff;
}

.assessment-content,
.summary-content,
.context-block {
  color: #c1cee0;
  font-size: 12px;
  line-height: 1.9;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.summary-content {
  margin-top: 18px;
  padding-top: 17px;
  border-top: 1px solid #293b55;
}

.summary-content strong,
.context-block strong,
.search-terms > strong {
  color: #91b7f5;
}

.summary-content p,
.context-block p {
  margin: 9px 0 0;
}

.search-terms {
  margin-top: 20px;
}

.tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}

.tag-list span {
  padding: 6px 10px;
  background: #1a2c47;
  color: #9ec2ff;
  border-radius: 5px;
  font-size: 10px;
}

.count-badge {
  padding: 6px 10px;
  border-radius: 20px;
  background: #1b304e;
  color: #9ec2ff;
  font-size: 10px;
  white-space: nowrap;
}

.finding-list {
  display: flex;
  flex-direction: column;
  gap: 15px;
}

.finding-card {
  padding: 19px;
  background: #0c1728;
  border: 1px solid #293b55;
  border-radius: 9px;
  min-width: 0;
}

.finding-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 14px;
  flex-wrap: wrap;
}

.finding-title {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
}

.finding-title h4 {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.finding-index {
  color: #7298d0;
  font-size: 11px;
  padding-top: 3px;
}

.finding-badges {
  display: flex;
  gap: 7px;
  flex-wrap: wrap;
}

.severity-badge,
.validation-badge {
  padding: 5px 9px;
  border-radius: 5px;
  font-size: 10px;
  white-space: nowrap;
}

.severity-badge.critical {
  color: #ff8793;
  background: #46222d;
}

.severity-badge.high {
  color: #ffad82;
  background: #422d27;
}

.severity-badge.medium {
  color: #f1d18a;
  background: #403821;
}

.severity-badge.low {
  color: #8fc8ff;
  background: #20364d;
}

.severity-badge.info {
  color: #b5bdce;
  background: #293449;
}

.validation-badge.verified {
  color: #6bd9a3;
  background: #193b32;
}

.validation-badge.rejected {
  color: #ff8793;
  background: #46222d;
}

.validation-badge.pending,
.validation-badge.needs_review {
  color: #f1d18a;
  background: #403821;
}

.finding-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 20px;
  margin-top: 15px;
  padding-bottom: 14px;
  border-bottom: 1px solid #25364d;
  color: #8297b4;
  font-size: 10px;
  overflow-wrap: anywhere;
}

.finding-section {
  margin-top: 17px;
  min-width: 0;
}

.finding-section strong {
  display: block;
  margin-bottom: 8px;
  color: #91b7f5;
  font-size: 11px;
}

.finding-section p {
  margin: 0;
  color: #b6c5da;
  font-size: 12px;
  line-height: 1.8;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.finding-section pre,
.raw-response pre {
  margin: 0;
  padding: 13px;
  background: #080f1b;
  border: 1px solid #263750;
  border-radius: 6px;
  color: #a9c9ef;
  font-size: 11px;
  line-height: 1.7;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  overflow-x: auto;
  max-width: 100%;
}

.fix-section {
  padding: 13px;
  background: #142c2b;
  border-radius: 6px;
}

.fix-section strong {
  color: #6bd9a3;
}

.fix-section p {
  color: #c0e4d4;
}

.finding-footer {
  display: flex;
  justify-content: space-between;
  gap: 25px;
  flex-wrap: wrap;
  margin-top: 20px;
  padding-top: 15px;
  border-top: 1px solid #293b55;
}

.confidence,
.repair-status {
  display: flex;
  align-items: center;
  gap: 9px;
  color: #8297b4;
  font-size: 10px;
}

.confidence strong {
  color: #8eb8ff;
}

.confidence-track {
  width: 85px;
  height: 5px;
  background: #293b55;
  border-radius: 5px;
  overflow: hidden;
}

.confidence-track div {
  height: 100%;
  background: #4c85e8;
}

.repair-status strong.eligible {
  color: #65d8a2;
}

.repair-status strong.ineligible {
  color: #f1bd84;
}

.validation-messages {
  margin-top: 16px;
  padding: 12px;
  background: #1a2639;
  border-radius: 6px;
  color: #aebed3;
  font-size: 11px;
}

.validation-messages strong {
  color: #91b7f5;
}

.validation-messages ul {
  padding-left: 18px;
  line-height: 1.8;
  overflow-wrap: anywhere;
}

.recommendation-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 13px;
}

.recommendation-list li {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  color: #b6c5da;
  font-size: 12px;
  line-height: 1.7;
}

.recommendation-list li span {
  flex-shrink: 0;
  width: 22px;
  height: 22px;
  display: grid;
  place-items: center;
  border-radius: 5px;
  background: #1b304e;
  color: #9ec2ff;
}

.llm-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 20px;
}

.llm-grid div {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.llm-grid span {
  color: #8297b4;
  font-size: 10px;
}

.llm-grid strong {
  color: #d5e3f6;
  font-size: 12px;
  overflow-wrap: anywhere;
}

.raw-response {
  margin-top: 23px;
  border-top: 1px solid #293b55;
  padding-top: 16px;
}

.raw-response summary {
  color: #91b7f5;
  font-size: 11px;
  cursor: pointer;
  margin-bottom: 13px;
}

.empty-findings,
.empty-state {
  padding: 38px 20px;
  text-align: center;
  color: #8297b4;
}

.empty-findings > span,
.empty-icon {
  font-size: 35px;
  color: #65d8a2;
}

.empty-findings h3,
.empty-state h3 {
  color: #d5e3f6;
  font-size: 15px;
}

.empty-findings p,
.empty-state p {
  font-size: 11px;
  line-height: 1.8;
}

.empty-state {
  padding: 55px 20px;
  background: #101b2d;
  border: 1px solid #263750;
  border-radius: 10px;
}

.empty-icon {
  color: #7298d0;
}

.page-footer {
  text-align: center;
  color: #60758f;
  font-size: 10px;
  padding: 10px;
}

@media (max-width: 900px) {
  .stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 600px) {
  .mode-selector {
    grid-template-columns: 1fr;
  }

  .page-heading,
  .result-heading {
    align-items: flex-start;
    flex-direction: column;
  }

  .stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .llm-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .panel {
    padding: 15px;
  }

  .finding-card {
    padding: 14px;
  }

  .confidence-track {
    width: 55px;
  }
}
</style>
