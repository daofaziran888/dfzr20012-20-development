import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import PartyDraftView from '@/views/PartyDraftView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/party-draft', name: 'party-draft', component: PartyDraftView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
