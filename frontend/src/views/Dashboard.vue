
<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getRepositories } from '../api/dependency'
import type { Repository } from '../types/dependency'

const repositories = ref<Repository[]>([])
const loading = ref(false)
const errorMessage = ref('')

async function loadRepositories() {
  loading.value = true
  errorMessage.value = ''

  try {
    repositories.value = await getRepositories()
  } catch (error) {
    errorMessage.value =
      error instanceof Error
        ? error.message
        : '获取仓库列表失败'
  } finally {
    loading.value = false
  }
}

onMounted(loadRepositories)
</script>

<template>
  <div class="dashboard">
    <section class="welcome-card">
      <div>
        <div class="eyebrow">AI DEVELOPMENT WORKSPACE</div>
        <h2>CodeFix Agent</h2>
        <p>
          面向代码仓库的智能分析与自动修复平台
        </p>
      </div>

      <div class="welcome-symbol">CF</div>
    </section>

    <section class="stats-grid">
      <article class="stat-card">
        <div class="stat-label">代码仓库</div>
        <div class="stat-value">
          {{ loading ? '--' : repositories.length }}
        </div>
        <div class="stat-description">
          已接入的代码仓库
        </div>
      </article>

      <article class="stat-card">
        <div class="stat-label">依赖分析</div>
        <div class="stat-value">Available</div>
        <div class="stat-description">
          支持仓库依赖关系分析
        </div>
      </article>

      <article class="stat-card">
        <div class="stat-label">AI 智能修复</div>
        <div class="stat-value">Ready</div>
        <div class="stat-description">
          正在接入工作台
        </div>
      </article>
    </section>

    <section class="content-card">
      <div class="section-header">
        <div>
          <h3>代码仓库</h3>
          <p>当前系统已接入的代码仓库</p>
        </div>

        <RouterLink
          to="/dependency-analysis"
          class="action-link"
        >
          进入依赖分析 →
        </RouterLink>
      </div>

      <div v-if="loading" class="empty-state">
        正在加载仓库...
      </div>

      <div v-else-if="errorMessage" class="error-state">
        {{ errorMessage }}
        <button @click="loadRepositories">
          重试
        </button>
      </div>

      <div
        v-else-if="repositories.length === 0"
        class="empty-state"
      >
        当前没有已接入的仓库。
      </div>

      <div v-else class="repository-list">
        <div
          v-for="repository in repositories"
          :key="repository.id"
          class="repository-item"
        >
          <div class="repository-icon">GIT</div>

          <div class="repository-info">
            <strong>{{ repository.name }}</strong>
            <span>
              ID: {{ repository.id }}
              <span v-if="repository.local_path">
                · {{ repository.local_path }}
              </span>
            </span>
          </div>

          <RouterLink
            to="/dependency-analysis"
            class="view-link"
          >
            查看
          </RouterLink>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.dashboard {
  display: flex;
  flex-direction: column;
  gap: 22px;
  color: #e8f1ff;
}

.welcome-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 175px;
  padding: 30px;
  border: 1px solid #304a70;
  border-radius: 14px;
  background: linear-gradient(115deg, #172d4c, #142238);
  box-sizing: border-box;
}

.eyebrow {
  color: #83a9e5;
  font-size: 10px;
  letter-spacing: 1.5px;
}

.welcome-card h2 {
  margin: 14px 0 8px;
  font-size: 28px;
}

.welcome-card p {
  color: #a9bbd4;
  font-size: 13px;
}

.welcome-symbol {
  font-size: 68px;
  font-weight: 900;
  color: #45699e;
  opacity: 0.6;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

.stat-card,
.content-card {
  padding: 22px;
  border: 1px solid #26374f;
  border-radius: 12px;
  background: #111e30;
}

.stat-label {
  color: #92a7c4;
  font-size: 12px;
}

.stat-value {
  margin-top: 17px;
  font-size: 27px;
  font-weight: 700;
}

.stat-description {
  margin-top: 9px;
  color: #758ba9;
  font-size: 11px;
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 20px;
}

.section-header h3 {
  margin: 0;
  font-size: 16px;
}

.section-header p {
  color: #8197b4;
  font-size: 11px;
}

.action-link,
.view-link {
  color: #82b2ff;
  font-size: 12px;
  text-decoration: none;
}

.repository-list {
  display: flex;
  flex-direction: column;
}

.repository-item {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 15px 0;
  border-top: 1px solid #26364b;
}

.repository-icon {
  width: 38px;
  height: 38px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: #203653;
  color: #9dc1ff;
  font-size: 10px;
  font-weight: 700;
}

.repository-info {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 6px;
}

.repository-info strong {
  font-size: 13px;
}

.repository-info span {
  overflow: hidden;
  color: #8398b4;
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.empty-state,
.error-state {
  padding: 30px;
  text-align: center;
  color: #91a5c0;
  font-size: 13px;
}

.error-state {
  color: #f59b9b;
}

.error-state button {
  margin-left: 12px;
  padding: 6px 12px;
  border: 1px solid #45648c;
  border-radius: 6px;
  background: #203653;
  color: white;
  cursor: pointer;
}

@media (max-width: 800px) {
  .stats-grid {
    grid-template-columns: 1fr;
  }

  .welcome-card {
    padding: 20px;
  }
}
</style>
