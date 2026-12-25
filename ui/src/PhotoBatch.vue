<script setup lang="ts">
import {computed,ref} from 'vue'
import {ArrowUp, ArrowDown, Images, Plus, X} from '@lucide/vue'
const props=defineProps<{initial:File[]; existing?:{title:string;n:number}; guest:boolean; topic:string}>()
const emit=defineEmits<{save:[string,File[]];cancel:[]}>()
const files=ref([...props.initial])
const title=ref(props.existing?.title || props.initial[0]?.name.replace(/\.[^.]+$/,'').slice(0,120) || '')
const picker=ref<HTMLInputElement>()
const base=props.existing?.n || 0
const limit=props.guest?2:8
const size=computed(()=>files.value.reduce((n,f)=>n+f.size,0)/1048576)
const error=computed(()=>{
 if(files.value.some(f=>!(/\.(png|webp|jpe?g)$/i.test(f.name))))return '多选时只能合并图片。请移除其他格式的文件。'
 if(files.value.length+base>80)return '每份资料最多 80 页，请减少图片或另建一份。'
 if(size.value>limit)return '这批图片超过 '+limit+' MB，可移除几张，保存后分批补充。'
 return ''
})
function add(e:Event){
 const field=e.target as HTMLInputElement
 files.value.push(...Array.from(field.files||[]))
 field.value=''
}
function move(i:number,by:number){
 const [file]=files.value.splice(i,1)
 if(file)files.value.splice(i+by,0,file)
}
</script>
<template>
 <form class="photo-batch" @submit.prevent="emit('save',title.trim(),files)">
  <h2><Images/>{{existing?'补充图片':'新建图片资料'}}</h2>
  <p class="hint">{{existing?'《'+existing.title+'》已有 '+base+' 页，新图片将依次加在末尾。':'保存到「'+topic+'」。每张图片占一页，可调整顺序，之后还能继续补充。'}}</p>
  <label>资料名称<input required v-model="title" maxlength="120" placeholder="例如，资本论 · 第一章"/></label>
  <div class="add">
   <button class="choose" type="button" @click="picker?.click()"><Plus/>{{files.length?'继续选图':'选择图片'}}</button>
   <input hidden ref="picker" type="file" multiple accept=".jpg,.jpeg,.png,.webp" @change="add"/>
   <small>本次 {{files.length}} 张 · {{size.toFixed(1)}} / {{limit}} MB</small>
  </div>
  <div class="sheet" v-for="(f,i) in files" :key="i">
   <div><small>第 {{base+i+1}} 页</small><b>{{f.name}}</b></div>
   <button type="button" :disabled="!i" :aria-label="'上移 '+f.name" @click="move(i,-1)"><ArrowUp/></button>
   <button type="button" :disabled="i===files.length-1" :aria-label="'下移 '+f.name" @click="move(i,1)"><ArrowDown/></button>
   <button type="button" :aria-label="'移除 '+f.name" @click="files.splice(i,1)"><X/></button>
  </div>
  <p v-if="error" role="alert">{{error}}</p>
  <p class="hint">支持 JPG、PNG、WebP。每份最多 80 页。保存后可选择整份识别。</p>
  <div class="flex"><button type="button" @click="emit('cancel')">取消</button>
   <button class="primary" :disabled="!!error || !title.trim() || !files.length">{{existing?'追加 '+files.length+' 页':files.length>1?'合并为一份资料':'保存资料'}}</button></div>
 </form>
</template>
<style scoped>
.photo-batch{overflow-wrap:anywhere}
.sheet,.add{display:flex;align-items:center;gap:.3rem;padding:.55rem 0;font-size:var(--label)}
.sheet{border-bottom:1px solid var(--line)}
.sheet>div{min-width:0;flex:1}
.sheet button{padding:0;min-width:40px}
small{display:block;color:var(--dim);font-size:var(--caption)}
.add{justify-content:space-between;flex-wrap:wrap}
.choose{background:var(--mint);color:var(--green)}
p[role=alert]{color:#993423}
</style>
