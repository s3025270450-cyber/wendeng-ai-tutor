<script setup lang="ts">
import {ref,onMounted} from 'vue'
import {LogOut} from '@lucide/vue'
import {api,alertUser,fail} from './api'
const emit=defineEmits<{leave:[]}>()
const props=defineProps<{admin?:boolean}>()
const day=new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Shanghai'})
const user=ref<any>(),view=ref('account'),report=ref<any>(),cfg=ref<any>()
const password=ref(''),newPass=ref(''),recovery=ref(''),email=ref(''),code=ref(''),query=ref(''),busy=ref(false)
const date=(s:string)=>new Date(s).toLocaleString('zh-CN')
const mb=(n:number)=>(n/1048576).toFixed(1)
const price=(i:number,o:number)=>((i*2+o*8)/1000000).toFixed(3)
async function run(fn:()=>Promise<void>){
 if(busy.value)return
 busy.value=true
 try{await fn()}catch(e){fail(e)}finally{busy.value=false}
}
async function load(){
  if(view.value==='admin'){
    report.value=await api('/admin?q='+encodeURIComponent(query.value))
    cfg.value={...report.value.limits,previous:report.value.limits.spare}
  }else user.value=await api('/account')
}
onMounted(()=>run(load))
function tab(name:string){
 view.value=name
 password.value=newPass.value=recovery.value=code.value=''
 void run(load)
}
async function secure(action:string){
 if(action==='delete' && !confirm('确定注销账号并删除个人空间的资料和历史对话？此操作无法撤销。'))return
 if(action==='password' && !confirm('改密会退出所有设备并使旧恢复码失效。确认继续？'))return
 const data=await api('/account/security/'+action,'POST',{password:password.value,new:newPass.value})
 if(data.recovery){recovery.value=data.recovery;password.value='';return}
 location.reload()
}
async function save(url:string,body:any,method='PUT'){
 await api(url,method,body)
 if(url==='/account')location.reload()
 else{alertUser('已更新');await load()}
}
async function bind(){
 await api('/account/email','POST',{email:email.value,password:password.value,code:code.value})
 alertUser(code.value?'邮箱已验证':'验证码已发送')
 if(code.value){password.value=code.value=email.value='';await load()}
}
</script>
<template>
  <section class="account">
    <h2>{{view==='admin'?'管理后台':'我的账号'}}</h2>
    <nav><button v-for="(v,k) in {account:'个人资料',security:'账号安全',devices:'登录设备'}" :key="k" :disabled="busy" :class="{sel:view===k}" @click="tab(k)">{{v}}</button>
      <button v-if="props.admin" :disabled="busy" :class="{sel:view==='admin'}" @click="tab('admin')">管理后台</button>
    </nav>
    <div :inert="busy" v-if="user && view==='account'">
      <p><b>{{user.username}}</b> · {{user.admin?'管理员':user.unlimited?'个人提问与识别不限额':user.plan==='plus' && user.until>=day?'进阶套餐至 '+user.until:'免费体验'}}</p>
      <div class="stats">
        <div>今日提问<b>{{user.used}} / {{user.limit ?? '不限'}}</b></div><div>识别页数<b>{{user.ocr}} / {{user.unlimited?'不限':25}}</b></div>
      </div>
      <p class="hint">每天北京时间零点刷新。模型有平台总额度限制。公测期间不收款。</p>
      <form @submit.prevent="run(()=>save('/account',{nickname:user.nickname}))">
        <label>显示昵称<input v-model="user.nickname" maxlength="24" required/></label>
        <button class="primary">保存昵称</button>
      </form>
      <p class="hint">{{user.email || (user.mail?'可在账号安全中绑定邮箱。':'暂未启用邮箱验证，请在账号安全中保存恢复码。')}}</p>
    </div>
    <div v-if="view==='security' && user" :inert="busy">
      <p class="hint">以下操作需要当前密码。新恢复码生成后，旧码立即失效。</p>
      <label>当前密码<input type="password" autocomplete="current-password" v-model="password"/></label>
      <button class="choice" :disabled="!password" @click="run(()=>secure('recovery'))">生成新恢复码</button>
      <p class="backup" v-if="recovery">仅显示一次，请保存<br/><code>{{recovery}}</code></p>
      <label>新密码<input v-model="newPass" minlength="10" type="password" autocomplete="new-password" placeholder="至少 10 位"/></label>
      <button class="primary" :disabled="!password || newPass.length<10" @click="run(()=>secure('password'))">修改密码并重新登录</button>
      <form v-if="user.mail" @submit.prevent="run(bind)">
        <label>绑定邮箱<input type="email" v-model="email" required/></label>
        <label>验证码<input v-model="code" placeholder="首次发送留空"/></label>
        <button class="choice" :disabled="!password">{{code?'验证并绑定':'发送验证码'}}</button>
      </form>
      <p v-if="!user.admin"><button class="danger" :disabled="!password" @click="run(()=>secure('delete'))">注销并删除账号</button></p>
    </div>
    <div v-if="view==='devices' && user" :inert="busy">
      <div class="card" v-for="s in user.sessions" :key="s.id">
        <b>{{s.current?'当前设备':'其他会话'}} · {{date(s.created)}}</b>
        <p class="hint">{{s.device}}</p>
        <button v-if="!s.current" class="danger" @click="run(()=>save('/account/sessions/'+s.id,undefined,'DELETE'))">下线此设备</button>
      </div>
    </div>
    <div v-if="view==='admin' && report" :inert="busy">
      <h3>今日概览 <button @click="run(load)">刷新</button></h3>
      <div class="stats">
        <div v-for="(v,k) in {进入次数:'visits',新增账号:'signup',累计用户:'accounts',有效会话:'online',提问:'question',上传:'upload',模型调用:'calls',异常:'failures',平均毫秒:'ms'}" :key="k">{{k}}<b>{{report.stats[v] || 0}}</b></div>
      </div>
      <p class="hint">输入 / 输出 {{report.stats.inputs}} / {{report.stats.outputs}} tokens · 参考费用约 ¥{{price(report.stats.inputs,report.stats.outputs)}}。按每百万输入 2 元、输出 8 元估算，未计 {{report.stats.unpriced}} 次缺失用量，实际以服务商账单为准。</p>
      <p class="hint">数据库 {{mb(report.stats.storage)}} MB <span v-if="report.stats.memory"> · 应用内存 {{mb(report.stats.memory)}} MB</span></p>
      <details><summary>近期异常（不含对话正文）</summary>
        <p v-for="e in report.errors" :key="e.created">{{date(e.created)}} · {{e.stage}} · {{e.status}} · {{e.elapsed}} ms</p>
        <p v-if="!report.errors.length">暂无异常</p>
      </details>
      <details><summary>调整平台额度 · 剩余 {{report.limits.spare}} 次调用</summary>
        <form @submit.prevent="run(()=>save('/admin/limits',cfg))">
          <label>平台每日模型调用上限<input type="number" min="0" max="5000" required v-model.number="cfg.calls"/></label>
          <label>平台总剩余模型调用次数<input type="number" min="0" max="100000" required v-model.number="cfg.spare"/></label>
          <label>访客每日提问上限（同网络共享）<input type="number" min="0" max="30" required v-model.number="cfg.guest_questions"/></label>
          <label><input type="checkbox" v-model="cfg.registration"/> 开放注册</label><button class="primary">保存平台设置</button>
        </form>
      </details>
      <h3>账号与套餐</h3>
      <form class="search" @submit.prevent="run(load)"><input v-model="query" aria-label="用户名搜索" placeholder="按用户名搜索，显示最近 30 条"/><button>查询</button></form>
      <p class="hint" v-if="!report.users.length">暂无匹配账号</p>
      <details v-for="u in report.users" :key="u.id">
        <summary>{{u.username}} · {{u.disabled?'已停用':u.unlimited?'个人不限额':u.plan==='plus' && u.plan_until>=day?'进阶':'免费'}} · 今日 {{u.used}} 问</summary>
        <form @submit.prevent="run(()=>save('/admin/users/'+u.id,{plan:u.plan,plan_until:u.plan==='plus'?u.plan_until:null,disabled:u.disabled,daily_limit:u.daily_limit}))">
          <p v-if="u.unlimited" class="hint">已单独开通提问与识别不限额。基础额度和套餐在取消该权限后生效。</p>
          <label>基础每日提问额度<input type="number" required min="0" max="500" v-model.number="u.daily_limit"/></label>
          <label>套餐<select v-model="u.plan"><option value="free">免费</option><option value="plus">进阶 · 每日至少 60 问</option></select></label>
          <label v-if="u.plan==='plus'">有效期至<input type="date" v-model="u.plan_until" required/></label>
          <label><input type="checkbox" v-model="u.disabled"/> 停用账号并下线所有设备</label><button class="primary">保存账号设置</button>
        </form>
      </details>
    </div>
    <footer v-if="!props.admin"><button :disabled="busy" @click="emit('leave')"><LogOut/>退出登录</button></footer>
    <p v-if="busy" role="status">处理中…</p>
  </section>
</template>
<style scoped>
footer{border-top:1px solid var(--line);margin-top:1.2rem;padding-top:.6rem}
footer button{color:var(--dim);font-size:var(--label)}
.account{overflow-wrap:anywhere}
nav,.search{display:flex;gap:4px;flex-wrap:wrap;align-items:center}
nav{border-bottom:1px solid var(--line);margin-bottom:1rem;padding-bottom:.6rem}
nav button,.stats{font-size:var(--label)}
.sel,.stats div,.backup{background:var(--mint);color:var(--green)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(6.8rem,1fr));gap:.5rem}
.stats div,.backup{padding:.7rem;border-radius:.8rem}
.stats b{display:block;font-size:1.2rem;line-height:1.6}
details{padding:.75rem 0;border-top:1px solid var(--line)}
summary{cursor:pointer;color:var(--green)}
.search input{flex:1;min-width:6rem}
code{user-select:all}
</style>
