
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
        {
          path: 'dashboard',
          name: 'Dashboard',
          component: () => import('../views/Dashboard.vue'),
          meta: {
            title: '工作台',
          },
        },
        {
          path: 'dependency-analysis',
          name: 'DependencyAnalysis',
          component: () =>
            import('../views/DependencyAnalysis.vue'),
          meta: {
            title: '依赖分析',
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
