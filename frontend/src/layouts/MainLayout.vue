
<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()

const pageTitle = computed(() =>
  String(route.meta.title ?? '工作台'),
)
</script>

<template>
  <div class="app-shell">
    <!-- 左侧导航 -->
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-logo">CF</div>
        <div class="brand-info">
          <h2>CodeFix Agent</h2>
          <span>AI CODE REPAIR PLATFORM</span>
        </div>
      </div>

      <div class="sidebar-section">
        WORKSPACE
      </div>

      <nav class="navigation">
            <RouterLink
              to="/dashboard"
              class="nav-item"
            >
              <span class="nav-icon">⌂</span>
              <span>工作台</span>
            </RouterLink>

            <RouterLink
              to="/repository-management"
              class="nav-item"
            >
              <span class="nav-icon">▤</span>
              <span>仓库管理</span>
            </RouterLink>

            <RouterLink
              to="/dependency-analysis"
              class="nav-item"
            >
              <span class="nav-icon">⌘</span>
              <span>依赖分析</span>
            </RouterLink>

            <RouterLink
              to="/diagnosis"
              class="nav-item"
            >
              <span class="nav-icon">⌕</span>
              <span>Bug 智能诊断</span>
            </RouterLink>
                  <RouterLink
            to="/repair-management"
            class="nav-item"
          >
            <span class="nav-icon">⚙</span>
            <span>AI 智能修复</span>
          </RouterLink>
      </nav>

      <div class="sidebar-bottom">
        <div class="status-dot"></div>
        <span>CodeFix Workspace</span>
      </div>
    </aside>

    <!-- 右侧主区域 -->
    <div class="main-area">
      <header class="topbar">
        <div>
          <div class="breadcrumb">
            CODEFIX AGENT / WORKSPACE
          </div>
          <h1>{{ pageTitle }}</h1>
        </div>

        <div class="topbar-status">
          <span class="status-dot"></span>
          System Workspace
        </div>
      </header>

      <main class="page-content">
        <RouterView />
      </main>
    </div>
  </div>
</template>

<style scoped>
.app-shell {
  min-height: 100vh;
  display: flex;
  background: #0b1220;
  color: #e8f1ff;
  font-family: Inter, "Segoe UI", sans-serif;
}

.sidebar {
  width: 240px;
  min-width: 240px;
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background: #101b2d;
  border-right: 1px solid #24334a;
  padding: 24px 16px;
  box-sizing: border-box;
}

.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 4px 8px 32px;
}

.brand-logo {
  width: 38px;
  height: 38px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 10px;
  background: #3569dc;
  color: white;
  font-weight: 800;
}

.brand-info h2 {
  margin: 0;
  font-size: 15px;
}

.brand-info span {
  display: block;
  margin-top: 5px;
  color: #8297b4;
  font-size: 9px;
  letter-spacing: 0.7px;
}

.sidebar-section {
  padding: 12px 10px;
  color: #7187a5;
  font-size: 10px;
  letter-spacing: 1.2px;
  font-weight: 700;
}

.navigation {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px;
  border-radius: 8px;
  color: #a9bad1;
  font-size: 13px;
  text-decoration: none;
  transition: 0.2s;
}

.nav-item:hover {
  background: #1b2b43;
  color: white;
}

.nav-item.router-link-active {
  background: #203d69;
  color: #8db8ff;
  font-weight: 600;
}

.nav-icon {
  width: 20px;
  text-align: center;
  font-size: 19px;
}

.sidebar-bottom {
  display: flex;
  align-items: center;
  gap: 9px;
  margin-top: auto;
  padding: 16px 8px 4px;
  border-top: 1px solid #26364b;
  color: #91a5c0;
  font-size: 11px;
}

.status-dot {
  width: 7px;
  height: 7px;
  flex-shrink: 0;
  border-radius: 50%;
  background: #35c98b;
}

.main-area {
  flex: 1;
  min-width: 0;
}

.topbar {
  min-height: 88px;
  padding: 18px 30px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid #24334a;
  background: #101b2d;
  box-sizing: border-box;
}

.breadcrumb {
  color: #8197b4;
  font-size: 10px;
  letter-spacing: 1px;
}

.topbar h1 {
  margin: 7px 0 0;
  font-size: 21px;
}

.topbar-status {
  display: flex;
  align-items: center;
  gap: 9px;
  color: #a7bad3;
  font-size: 12px;
}

.page-content {
  padding: 28px;
}

@media (max-width: 768px) {
  .sidebar {
    width: 68px;
    min-width: 68px;
    padding: 18px 8px;
  }

  .brand {
    justify-content: center;
    padding: 4px 0 28px;
  }

  .brand-info,
  .sidebar-section,
  .nav-item span:not(.nav-icon),
  .sidebar-bottom span {
    display: none;
  }

  .nav-item {
    justify-content: center;
    padding: 12px 4px;
  }

  .sidebar-bottom {
    justify-content: center;
  }

  .topbar {
    padding: 16px;
  }

  .page-content {
    padding: 16px;
  }
}
</style>
