<script setup lang="ts">
import { ref } from 'vue'
import { Lightbulb, ArrowRight, BookOpen, KeyRound } from '@lucide/vue'
import ReadingSize from './ReadingSize.vue'
import { api, fail } from './api'
const props = defineProps<{guest?:boolean}>()
const mode=ref(props.guest?'register':'welcome')
const username=ref(''),password=ref(''),recovery=ref(''),keep=ref(false),busy=ref(false),message=ref('')
function tab(s:string) {
  mode.value=s
  password.value=recovery.value=message.value=''
}
function done(){ location.reload() }
async function submit(action:string){
  if(busy.value)return
  busy.value=true
  try {
    const data = action==='guest'? {} : {username:username.value,password:password.value,
      ...(action==='register'?{keep:keep.value}:action==='reset'?{recovery:recovery.value}:{})}
    const result=await api('/auth/'+action,'POST',data)
    password.value=''
    if(action==='reset'){tab('login');message.value='密码已重置，请登录后重新生成恢复码。';return}
    if(result.recovery){tab('backup');recovery.value=result.recovery;return}
    done()
  }catch(e){fail(e)}finally{busy.value=false}
}
</script>
<template>
  <div class="gate">
    <div class="brand" v-if="!guest"><i><Lightbulb/></i>问灯 <small>学习助手</small><ReadingSize/></div>
    <template v-if="mode==='welcome'">
      <h1>今天想弄明白什么？</h1>
      <p>带着问题、课本或一张手写笔记，和问灯一起梳理思路。</p>
      <button class="primary full" :disabled="busy" @click="submit('guest')"><BookOpen/>直接体验<ArrowRight/></button>
      <small>无需注册 · 临时空间最多保留 2 小时，退出即清空</small>
      <div class="pair"><button class="outline" @click="tab('login')">登录</button><button class="outline" @click="tab('register')">注册账号</button></div>
      <small>登录后可跨设备继续学习，保存自己的资料、会话与偏好。</small>
    </template>
    <template v-else-if="mode==='backup'">
      <h2><KeyRound/>请妥善保存恢复码</h2>
      <p>仅展示一次。忘记密码时用它重置密码，请勿发给他人。</p>
      <code>{{ recovery }}</code>
      <button class="primary full" @click="done">已保存，进入问灯</button>
    </template>
    <form v-else @submit.prevent="submit(mode)">
      <h2>{{mode==='login'?'登录问灯':mode==='register'?'创建个人账号':'找回密码'}}</h2>
      <p v-if="message">{{message}}</p>
      <label>用户名<input autocomplete="username" required minlength="2" maxlength="28" placeholder="2–28 位中文、字母、数字、- 或 _" v-model="username"/></label>
      <label v-if="mode==='reset'">恢复码<input autocomplete="off" required type="password" v-model="recovery"/></label>
      <label>{{mode==='reset'?'新密码':'密码'}}<input type="password" :autocomplete="mode==='login'?'current-password':'new-password'" required minlength="10" maxlength="128" placeholder="至少 10 位，避免简单重复" v-model="password"/></label>
      <label class="keep" v-if="guest && mode==='register'"><input type="checkbox" v-model="keep"/> 把本次临时资料、对话和偏好一起保存</label>
      <small v-if="guest">登录已有账号或不勾选保留时，本次访客内容将清空。</small>
      <button class="primary full" :disabled="busy">{{mode==='login'?'登录':mode==='register'?'完成注册':'重置密码'}}</button>
      <div class="pair">
        <button type="button" @click="tab(mode==='login'?'register':'login')">{{mode==='login'?'注册账号':'已有账号，登录'}}</button>
        <button type="button" v-if="mode==='login'" @click="tab('reset')">忘记密码</button>
        <button type="button" v-if="!guest" @click="tab('welcome')">返回</button>
      </div>
    </form>
    <details v-if="mode!=='backup'">
      <summary>公测说明与数据使用</summary>
      <p>本次免费体验面向成人。请使用有权使用的非敏感资料，不要输入真实学生信息。在线提问、相关上下文、所选原页和识别内容将发送至 DeepSeek。AI 回答仅供参考。</p>
      <p>账号内的资料和学习记录保存在服务器，可在账号设置中管理或注销。临时空间退出后清除，过期数据定期清理。系统为限额、防滥用保留短期统计和安全日志，备份可能延后清除。</p>
    </details>
  </div>
</template>
<style scoped>
.gate h1,.gate h2{color:var(--ink);margin:.7rem 0}
.gate .full{width:100%;margin:1.2rem 0 .65rem;min-height:3rem}
.gate .pair{display:flex;flex-wrap:wrap;gap:.6rem;margin:1rem 0 .5rem}
.gate .outline{flex:1;border:1px solid #c8ddd4;color:var(--green);min-height:2.7rem}
.gate small,.gate details{font-size:var(--caption);color:#586f67}
.gate summary{cursor:pointer}
.gate details{border-top:1px solid var(--line);padding-top:1rem;margin-top:1.5rem}
.gate code{display:block;padding:1rem;background:var(--mint);overflow-wrap:anywhere;user-select:all}
.gate input[type=checkbox]{width:auto}
</style>
