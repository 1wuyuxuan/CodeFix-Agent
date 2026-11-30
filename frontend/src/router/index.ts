import { createRouter, createWebHistory } from 'vue-router'
import MainLayout from '../layouts/MainLayout.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),

  routes: [
    {
      path: '/',
      component: MainLayout,
      redirect: '/dashboard',

      children: [
        // 工作台
        {
          path: 'dashboard',
          name: 'Dashboard',
          component: () => import('../views/Dashboard.vue'),
          meta: {
            title: '工作台',
          },
        },

        // 仓库管理（新增）
        {
          path: 'repository-management',
          name: 'RepositoryManagement',
          component: () =>
            import('../views/RepositoryManagement.vue'),
          meta: {
            title: '仓库管理',
          },
        },

        // 依赖分析
        {
          path: 'dependency-analysis',
          name: 'DependencyAnalysis',
          component: () =>
            import('../views/DependencyAnalysis.vue'),
          meta: {
            title: '依赖分析',
          },
        },
        // Bug 智能诊断
        {
          path: 'diagnosis',
          name: 'Diagnosis',
          component: () =>
            import('../views/Diagnosis.vue'),
          meta: {
            title: 'Bug 智能诊断',
          },
        },

        // AI 智能修复
        {
          path: 'repair-management',
          name: 'RepairManagement',
          component: () =>
            import('../views/RepairManagement.vue'),
          meta: {
            title: 'AI 智能修复',
          },
        },
      ],
    },

    {
      path: '/:pathMatch(.*)*',
      redirect: '/dashboard',
    },
  ],
})

export default router