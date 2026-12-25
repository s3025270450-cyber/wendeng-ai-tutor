<script setup lang="ts">
import { ref,onMounted,computed,nextTick } from 'vue'
import { Bookmark, Library, Search, ChevronLeft, ChevronRight, BookOpen, Plus, Link2, Trash2 } from '@lucide/vue'
import { api,alertUser,fail,type Doc,type Lesson } from './api'
type Row={id:string;title:string;kind?:string;origin?:string;lesson_id?:string;n?:number;snippet?:string;part?:number;page?:number;plan?:string;changed?:boolean}
type Point={part:number;page:number|null;title:string}
type Reading={kind:string;page_count:number;total:number;title:string;origin:string;revision:number;current:{part:number;page:number|null;heading:string;text:string};outline:Point[];hits:Point[];matches:number;mark?:{plan:string;revision:number}}
const props=defineProps<{course:Lesson;files:Doc[];start?:{id:string;part:number;page?:number;revision?:number};guest:boolean}>()
const emit=defineEmits<{changed:[];review:[id:string,origin:string,page:number];deleted:[id:string];append:[target:{id:string;title:string;n:number;revision:number}];upload:[];choose:[id:string,part:number,revision:number,page?:number]}>()
const rows=ref<Row[]>([]),query=ref(''),offset=ref(0),more=ref(false),marked=ref(false)
const reading=ref<Reading>(),key=ref(''),term=ref(''),plan=ref(''),busy=ref(false),hitOffset=ref(0),warning=ref('')
const attached=computed(()=>props.files.some(f=>f.id===key.value))
const screen=ref<HTMLElement>()
async function top(){await nextTick();const d=screen.value?.closest('.dialog');if(d)d.scrollTop=0}
async function run(fn:()=>Promise<void>){
 if(busy.value)return
 busy.value=true
 try{await fn()}catch(e){fail(e)}finally{busy.value=false}
}
async function list(skip=0){
 const d=marked.value?{items:await api('/study/marks'),more:false}:await api('/study/library','POST',{q:query.value.trim(),offset:skip})
 offset.value=skip;rows.value=d.items;more.value=d.more;reading.value=undefined;key.value='';await top()
}
async function load(part=1,page?:number,skip=0,find=false){
 const url='/study/read/'+key.value
 let data:Reading=await api(url,'POST',{part,page,q:term.value.trim(),offset:skip})
 if(find && data.hits[0] && data.hits[0].part!==data.current.part)
   data=await api(url,'POST',{part:data.hits[0].part,q:term.value.trim(),offset:skip})
 reading.value=data;plan.value=data.mark?.plan||'';hitOffset.value=skip
 if(find && term.value.trim() && !data.matches)alertUser('正文没有匹配的文字，扫描件需先识别保存')
 await top()
}
async function read(row:Row){
 key.value=row.id;term.value=marked.value?'':query.value;warning.value=row.changed?'资料已更新，请核对原页后重新保存书签。':''
 await load(row.part,row.changed?row.page:undefined,0,!marked.value && !!query.value)
}
async function erase(id:string,title:string,lesson:string){
 if(!window.confirm('删除《'+title+'》的原件？所有主题中的引用、书签和识别稿都会移除。历史问答保留。此操作无法撤销。'))return
 await api('/lessons/'+lesson+'/materials/'+id,'DELETE')
 emit('deleted',id)
 alertUser('已删除《'+title+'》')
 await list(rows.value.length===1?Math.max(0,offset.value-20):offset.value)
}
async function attach(){
 await api('/study/links/'+props.course.id+'/'+key.value,'PUT')
 emit('changed')
 alertUser('已引用到当前主题，无需重复上传')
}
async function save(remove=false){
 const r=reading.value!
 if(remove)await api('/study/marks/'+key.value+'/'+r.current.part,'DELETE')
 else await api('/study/marks/'+key.value,'PUT',{part:r.current.part,revision:r.revision,plan:plan.value})
 warning.value=''
 await load(r.current.part,undefined,hitOffset.value)
 alertUser(remove?'已移除书签':'已保存到我的书签')
}
onMounted(()=>run(async()=>{
 if(!props.start)return list()
 const s=props.start;key.value=s.id
 await load(s.part,s.revision?undefined:s.page)
 if(s.revision && reading.value?.revision!==s.revision){
   warning.value='引用后资料有更新，此处是最新文字，请核对原页。'
   if(s.page)await load(1,s.page)
 }
}))
</script>
<template>
 <section class="shelf" ref="screen" :aria-busy="busy">
  <h2><Library/> 我的资料库</h2>
  <div :inert="busy">
   <template v-if="!reading">
    <nav>
     <button :class="{sel:!marked}" @click="run(async()=>{marked=false;await list()})"><BookOpen/>全部资料</button>
     <button :class="{sel:marked}" @click="run(async()=>{marked=true;await list()})"><Bookmark/>我的书签</button>
     <button @click="emit('upload')"><Plus/>添加资料</button>
    </nav>
    <p class="hint">{{guest?'临时空间，退出后清空。':'仅自己可见。'}}{{marked?'选择书签继续阅读。':'新增资料保存到「'+course.title+'」。可多选图片合为一份，也可打开已有图片继续补充。'}}</p>
    <form v-if="!marked" @submit.prevent="run(()=>list())"><input type="search" v-model="query" maxlength="100" placeholder="搜资料标题或正文" aria-label="搜资料标题或正文"/><button aria-label="搜索资料"><Search/></button></form>
    <div class="entry-row" v-for="r in rows" :key="r.id+'-'+r.part">
    <button class="result" @click="run(()=>read(r))">
     <span><b>{{r.title}}</b>
      <small v-if="marked">{{r.page?'第 '+r.page+' 页 · ':''}}第 {{r.part}} 段 {{r.changed?' · 已更新':''}}</small>
      <small v-else>{{r.origin}} · {{r.kind==='pdf'?r.n+' 页':r.kind==='photo'||r.kind==='album'?'图片 · '+r.n+' 页':'文本'}}{{files.some(f=>f.id===r.id)?' · 本主题已引用':''}}</small>
      <span v-if="r.plan || r.snippet">{{r.plan || r.snippet}}</span>
     </span><ChevronRight/>
    </button>
    <button v-if="!marked && r.lesson_id" class="remove" :aria-label="'删除资料 '+r.title" title="删除原件" @click="run(()=>erase(r.id,r.title,r.lesson_id!))"><Trash2/></button>
    </div>
    <p class="empty" v-if="!busy&&!rows.length">{{marked?'打开资料，保存书签和下次想问的问题。':'未找到相关资料。'}}</p>
    <nav v-if="offset || more"><button :disabled="!offset" @click="run(()=>list(offset-20))">上一批</button><button :disabled="!more" @click="run(()=>list(offset+20))">下一批</button></nav>
   </template>
   <template v-else>
    <button @click="run(()=>list(offset))"><ChevronLeft/>返回列表</button>
    <h3>{{reading.title}}</h3>
    <nav class="manage">
     <button v-if="reading.kind==='photo'||reading.kind==='album'" class="sel" @click="emit('append',{id:key,title:reading.title,n:reading.page_count,revision:reading.revision})"><Plus/>补充图片 · 已有 {{reading.page_count}} 页</button>
     <button v-if="reading.current.page" @click="emit('review',key,reading.origin,reading.current.page)">{{attached?'识别与校对':'去来源主题识别与校对'}}</button>
     <button class="remove" @click="run(()=>erase(key,reading!.title,reading!.origin))"><Trash2/>删除原件</button>
    </nav>
    <p v-if="warning" class="hint">{{warning}}</p>
    <form @submit.prevent="run(()=>load(reading!.current.part,undefined,0,true))"><input type="search" aria-label="文内搜索" placeholder="在这份资料里搜索" maxlength="100" v-model="term"/><button aria-label="查找原文"><Search/></button></form>
    <details v-if="reading.matches" :key="key+hitOffset+reading.matches">
     <summary>匹配 {{reading.matches}} 段 · 展开定位</summary>
     <button class="result" v-for="h in reading.hits" :key="h.part" @click="run(()=>load(h.part,undefined,hitOffset))">第 {{h.part}} 段　{{h.title}}</button>
     <button v-if="hitOffset" @click="run(()=>load(reading!.current.part,undefined,hitOffset-20))">上一批</button>
     <button v-if="hitOffset+20<reading.matches" @click="run(()=>load(reading!.current.part,undefined,hitOffset+20))">下一批</button>
    </details>
    <select v-if="reading.outline.length" aria-label="章节定位" value="" @change="e=>run(()=>load(Number((e.target as HTMLSelectElement).value)))">
     <option value="">按标题跳转 · 自动识别</option>
     <option v-for="o in reading.outline" :key="o.part" :value="o.part">{{o.title}} · {{o.page?o.page+' 页':o.part+' 段'}}</option>
    </select>
    <nav class="pager"><button aria-label="上一段" :disabled="reading.current.part<=1" @click="run(()=>load(reading!.current.part-1))"><ChevronLeft/></button>
     <small>{{reading.current.page?'原页 '+reading.current.page+' · ':''}}第 {{reading.current.part}} / {{reading.total}} 段</small>
     <button aria-label="下一段" :disabled="reading.current.part>=reading.total" @click="run(()=>load(reading!.current.part+1))"><ChevronRight/></button>
    </nav>
    <small v-if="reading.current.heading">{{reading.current.heading}}</small>
    <div v-if="reading.current.text" class="paper" :key="reading.current.part" tabindex="0">{{reading.current.text}}</div>
    <details v-if="reading.current.page" :open="!reading.current.text"><summary>查看第 {{reading.current.page}} 页原图</summary><img :src="'/api/materials/'+key+'/pages/'+reading.current.page" alt="资料原页"/></details>
    <nav v-if="attached">
      <button class="primary" v-if="reading.current.text" @click="emit('choose',key,reading.current.part,reading.revision)">带本段文字提问</button>
      <button v-if="reading.current.page" @click="emit('choose',key,reading.current.part,reading.revision,reading.current.page)">带原图提问</button>
    </nav>
    <button v-else class="primary" @click="run(attach)"><Link2/>引用到「{{course.title}}」</button>
    <small v-if="attached && reading.current.page">带原图提问时，发送后仅本轮会向 DeepSeek 提交这张原页。</small>
    <label>下次从这里继续<input v-model="plan" maxlength="180" placeholder="下次想问什么？（可不填）"/></label>
    <nav><button class="sel" @click="run(()=>save())"><Bookmark/>{{reading.mark?'更新书签':'保存书签'}}</button><button v-if="reading.mark" @click="run(()=>save(true))">移除书签</button></nav>
   </template>
  </div>
  <small v-if="busy">正在读取…</small>
 </section>
</template>
<style scoped>
.shelf{overflow-wrap:anywhere}
nav,form,.result{display:flex;gap:.4rem;align-items:center}
nav{flex-wrap:wrap;margin:.6rem 0}
nav button,form button{font-size:var(--label);padding:.42rem .65rem}
.sel,form button{background:var(--mint);color:var(--green)}
form input{flex:1;min-width:0}
.result,.pager{justify-content:space-between;width:100%;text-align:left}
.entry-row{display:flex;align-items:center;border-top:1px solid var(--line)}
.entry-row .result,.result>span{min-width:0;flex:1}
.entry-row .remove{flex:0 0 44px;padding:0;min-height:44px}
.remove{color:#995040}
.remove:hover{background:#fff1ee}
.manage{justify-content:space-between}
.result{padding:.75rem .35rem;border-radius:0;font-size:var(--label)}
.result b,.shelf h3{color:var(--ink);font-size:var(--body)}
small{display:block;font-size:var(--caption);color:#537168}
.paper{white-space:pre-wrap;line-height:1.9}
summary{color:var(--green);cursor:pointer;padding:.6rem 0}
img{width:100%}
</style>
