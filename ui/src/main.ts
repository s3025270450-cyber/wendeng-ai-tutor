import { createApp } from 'vue'
import './style.css'
import App from './App.vue'
import { fail } from './api'
const app = createApp(App)
app.config.errorHandler = fail
app.mount('#app')
