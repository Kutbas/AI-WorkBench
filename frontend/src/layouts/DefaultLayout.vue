<template>
  <el-container class="layout">
    <el-aside width="200px" class="aside">
      <div class="brand">
        <span class="brand-name">AI-WorkBench</span>
      </div>
      <el-menu router :default-active="$route.path" class="menu">
        <el-menu-item index="/image-gen">
          <el-icon><Picture /></el-icon>
          <span>图像生成</span>
        </el-menu-item>
        <el-menu-item index="/somark">
          <el-icon><Document /></el-icon>
          <span>文档解析</span>
        </el-menu-item>
        <el-menu-item index="/text-clean">
          <el-icon><Brush /></el-icon>
          <span>文本清洗</span>
        </el-menu-item>
        <el-menu-item index="/settings">
          <el-icon><Setting /></el-icon>
          <span>设置</span>
        </el-menu-item>
      </el-menu>
      <!-- 未启用口令（token 为空）时没有登录态，不显示 -->
      <div class="aside-footer">
        <el-button v-if="loggedIn" link size="small" class="logout" :icon="SwitchButton" @click="logout">
          退出登录
        </el-button>
        <div class="mono version">AI-WorkBench v0.1</div>
      </div>
    </el-aside>
    <el-main class="main">
      <!-- 工具页面切换后保留状态（提示词、文本、任务进度）；设置页不缓存，每次进入读最新配置 -->
      <router-view v-slot="{ Component }">
        <keep-alive exclude="SettingsView">
          <component :is="Component" />
        </keep-alive>
      </router-view>
    </el-main>
  </el-container>
</template>

<script setup lang="ts">
import { Brush, Document, Picture, Setting, SwitchButton } from '@element-plus/icons-vue'
import { ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'
import { api, getToken, setToken } from '../api'

// 布局在登录之后才挂载，登录态在它的生命周期内不会变，取一次即可
const loggedIn = Boolean(getToken())
const router = useRouter()

// 退出登录 = 清本地 token + 让后端清掉图片预览用的 cookie。
// 也是凭证出问题时的自助入口：重新登录会下发新 cookie
async function logout() {
  try {
    await ElMessageBox.confirm('退出后需要重新输入口令才能进入，各面板里未提交的内容会清空。', '退出登录', {
      type: 'warning',
      confirmButtonText: '退出',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await api.post('/api/auth/logout')
  } catch {
    /* 后端不可达时本地凭证照常清 */
  }
  setToken('')
  router.push({ name: 'login' })
}
</script>

<style scoped>
.layout {
  height: 100%;
}

.aside {
  background: #fff;
  border-right: 1px solid #ebeef5;
  display: flex;
  flex-direction: column;
}

.brand {
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-bottom: 1px solid #ebeef5;
}

.brand-name {
  font-size: 17px;
  font-weight: 700;
  color: var(--el-color-primary);
  letter-spacing: 0.5px;
}

.menu {
  border-right: none;
  flex: 1;
}

.aside-footer {
  padding: 12px;
  text-align: center;
  color: #c0c4cc;
}

.logout {
  margin-bottom: 6px;
  color: #909399;
}

.main {
  padding: 20px;
  overflow-y: auto;
}
</style>
