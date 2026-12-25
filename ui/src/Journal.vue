<script setup lang="ts">
import { ref,onMounted } from 'vue'
import { History,Search,ArrowUpRight,Pencil,Trash2 } from '@lucide/vue'
import { api,alertUser,fail } from './api'
type Topic={id:string;branch:string;lesson_id:string;created:string;title:string;question:string;label:string}
const emit=defineEmits<{resume:[row:Topic];changed:[]}>()
const data=ref<{enabled:boolean;items:Topic[];more:boolean}>()
const q=ref(''),offset=ref(0),busy=ref(false),saving=ref(''),label=ref('')
async function reload(skip=0){
 data.value=await api('/study/topics','POST',{q:q.value,offset:skip})
 offset.value=skip;saving.value=''
}
async function run(fn:()=>Promise<void>){
 if(busy.value)return
 busy.value=true
 try{await fn()}catch(e){fail(e)}finally{busy.value=false}
}
async function toggle(){
 await api('/study/consent','PUT',{enabled:!data.value!.enabled})
 await reload();emit('changed')
}
async function change(id:string,remove=false){
 if(remove && !confirm(id==='all'?'关闭并清空所有回顾条目？原始对话和手动保存的偏好保留。':'从学习回顾中移除此条？原对话仍然保留。'))return
 await api('/study/topics/'+id,remove?'DELETE':'PUT',remove?undefined:{label:label.value})
 await reload();emit('changed')
 alertUser(remove?'已移除':'已更新标题')
}
onMounted(()=>run(()=>reload()))
</script>
<template>
 <h2><History/>学习回顾</h2>
 <div v-if="data" :inert="busy">
  <div class="panel">
    <b>{{data.enabled?'正在记录新问题':'自动回顾已关闭'}}</b>
    <p class="hint">开启后，只为之后提出的问题建立索引，保留时间、所属主题和原对话链接。新会话中可提示本主题相关旧问题。不会自动发送旧对话给模型，也不评估掌握程度。</p>
    <p class="hint">例如，开启后在「资本论」里问“什么是使用价值？” 再在同一主题新建会话，输入“使用价值”，就能看到旧问题提示。也可以在下方搜索，点「回到原问题」。</p>
    <button class="primary" @click="run(toggle)">{{data.enabled?'暂停记录与提示':'开启学习回顾'}}</button>
    <p class="hint" v-if="!data.enabled">暂停后仍能查看和整理已收录的问题。</p>
  </div>
  <form @submit.prevent="run(()=>reload())"><input type="search" aria-label="查找以前的问题" placeholder="搜索主题、问题或自定标题" v-model="q" maxlength="100"/><button aria-label="搜索回顾"><Search/></button></form>
  <div v-for="r in data.items" :key="r.id" class="item">
    <small>{{new Date(r.created).toLocaleDateString('zh-CN')}}　{{r.title}}</small>
    <b v-if="r.label">{{r.label}}</b><p>{{r.question}}</p>
    <form v-if="saving===r.id" @submit.prevent="run(()=>change(r.id))"><input v-model="label" maxlength="80" aria-label="回顾标题" placeholder="自定标题，不修改原问题"/><button>保存</button><button type="button" @click="saving=''">取消</button></form>
    <div v-else class="actions">
      <button @click="emit('resume',r)"><ArrowUpRight/>回到原问题</button>
      <button @click="saving=r.id;label=r.label"><Pencil/>标题</button>
      <button @click="run(()=>change(r.id,true))"><Trash2/>移除</button>
    </div>
  </div>
  <p class="hint" v-if="!data.items.length">{{q?'没有匹配的问题。':'暂时没有回顾记录。'}}</p>
  <div v-if="offset||data.more"><button :disabled="!offset" @click="run(()=>reload(offset-30))">上一批</button><button :disabled="!data.more" @click="run(()=>reload(offset+30))">下一批</button></div>
  <button v-if="data.enabled||data.items.length" @click="run(()=>change('all',true))">清空回顾并关闭</button>
 </div>
 <p v-if="busy" role="status">正在处理…</p>
</template>
<style scoped>
.panel{background:var(--off);border-radius:.9rem;padding:1rem}
.panel p{margin:.4rem 0 .8rem}
.item{padding:.9rem 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
.item p{margin:.4rem 0}
.item small{color:var(--green);display:block}
form{display:flex;align-items:center}
input{min-width:0;flex:1}
button{font-size:var(--label)}
</style>
