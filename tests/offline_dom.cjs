// Fixture-only DOM for running the extraction function with no browser process.
// Text rows have a fixed pitch. Only local inline styles and class rules apply.
const source = JSON.parse(require('fs').readFileSync(0, 'utf8'))
const window = {innerWidth: 1024, innerHeight: 720, scrollX: 0, scrollY: 0,
    scrollTo(x, y) { this.scrollY = y }}
const NodeFilter = {SHOW_TEXT: 4}
const defaults = {color:'rgb(0,0,0)', backgroundColor:'rgba(0,0,0,0)', backgroundImage:'none',
    opacity:'1', visibility:'visible', transform:'none', clipPath:'none', filter:'none',
    overflowX:'visible', overflowY:'visible', order:'0', outlineStyle:'none', boxShadow:'none',
    fontSize:'16px', content:'none', direction:'ltr', display:'block'}
const rules = {}
const parse = css => Object.fromEntries(css.split(';').filter(s => s.includes(':')).map(s => {
    let [key,...parts] = s.trim().split(':')
    key = key.replace(/^-webkit-/, 'webkit-').replace(/-([a-z])/g, (_, c) => c.toUpperCase())
    return [key, parts.join(':').trim()]
}))
function getComputedStyle(el, pseudo='') {
    if (!pseudo && el.style) return el.style
    const style = {...defaults, ...rules[el.attrs.class + pseudo]}
    if (!pseudo) {
        for (const key of ['visibility','color','fontSize','direction'])
            if (el.parentElement) style[key] = getComputedStyle(el.parentElement)[key]
        Object.assign(style, parse(el.attrs.style || ''))
        if (el.attrs.dir) style.direction = el.attrs.dir
        if ('hidden' in el.attrs) style.display = 'none'
        if (style.overflow) style.overflowX = style.overflowY = style.overflow
        if (style.outline) [style.outlineWidth,style.outlineStyle,style.outlineColor] = style.outline.split(" ")
        el.style = style
    }
    if (style.background) style.backgroundColor = style.background
    if (style.backgroundColor === '#fff') style.backgroundColor = 'rgb(255,255,255)'
    if (style.color === '#fff') style.color = 'rgb(255,255,255)'
    if (style.webkitTextFillColor === '#fff') style.webkitTextFillColor = 'rgb(255,255,255)'
    return style
}
class Item {
    constructor(input, parent=null) {
        this.parentElement = parent
        if (typeof input === 'string') {
            this.nodeType = 3
            this.data = input
        } else {
            this.nodeType = 1
            this.tagName = input[0].toUpperCase()
            this.attrs = input[1]
            this.nodes = input[2].map(n => new Item(n, this))
        }
    }
    serialize() { return this.nodeType === 3 ? this.data : [this.tagName, this.attrs, this.nodes.map(n=>n.serialize())] }
    get children() { return this.nodes.filter(n => n.nodeType === 1) }
    *walk() { for (const n of this.nodes || []) { yield n; yield* n.walk() } }
    querySelectorAll() { return [...this.walk()].filter(n => n.nodeType === 1) }
    getAttribute(k) { return this.attrs[k] }
    setAttribute(k,v) { this.attrs[k]=v }
    removeAttribute(k) { delete this.attrs[k] }
    closest(s) { return s.slice(1,-1) in this.attrs ? this : this.parentElement?.closest(s) }
    contains(n) { return n === this || !!n.parentElement && this.contains(n.parentElement) }
    append(n) { this.nodes.push(n); n.parentElement = this }
    after(n) { n.parentElement=this.parentElement; const list=this.parentElement.nodes; list.splice(list.indexOf(this)+1,0,n) }
    remove() { const list=this.parentElement.nodes; list.splice(list.indexOf(this),1) }
    checkVisibility() {
        return getComputedStyle(this).display !== 'none' && (!this.parentElement || this.parentElement.checkVisibility())
    }
    get innerText() {
        if (this.nodeType === 3) return getComputedStyle(this.parentElement).visibility === 'visible' ? this.data : ''
        if (!this.checkVisibility() || this.tagName === 'STYLE' || (suppressed && suppressed in this.attrs)) return ''
        if (this.tagName === 'BR') return '\n'
        const text = this.nodes.map(n=>n.innerText).join('')
        return this.tagName === 'P' && text ? text + '\n\n' : text
    }
    getBoundingClientRect() {
        const style = getComputedStyle(this)
        const left = parseFloat(style.marginLeft) || 0
        const width = parseFloat(style.width) || 400
        const height = style.height ? parseFloat(style.height) : 20
        const top = (this.y || 0) - window.scrollY
        return {left,top,width,height,right:left+width,bottom:top+height}
    }
    getClientRects() { return this.checkVisibility() ? [this.getBoundingClientRect()] : [] }
}
const root = new Item(source)
const elements = [root, ...root.querySelectorAll()]
const byTag = tag => elements.find(n => n.tagName===tag)
let suppressed, y=0
const covers = []
for (const el of elements) {
    if (el.tagName==='STYLE')
        for (const m of el.nodes.map(n=>n.data).join('').matchAll(/\.([\w:-]+)\{([^}]+)\}/g)) rules[m[1]]=parse(m[2])
    const s=getComputedStyle(el)
    el.y=y
    if (el.tagName==='P' && el.checkVisibility()) y+=40
    if (['absolute','fixed'].includes(s.position)) covers.push(el)
}
root.scrollWidth=window.innerWidth
root.scrollHeight=byTag('BODY').scrollHeight=y
const document = {
    documentElement:root, head:byTag('HEAD'), body:byTag('BODY'),
    querySelector:q=>elements.find(e => q[0]==='#' ? e.attrs.id===q.slice(1) : e.attrs.class===q.slice(1)),
    querySelectorAll:()=>elements,
    createTextNode:text=>new Item(text),
    createElement(tag) {
        const n=new Item([tag,{},[]])
        if (tag==='style') Object.defineProperty(n,'textContent',{set(text) {suppressed=text.match(/\[([^\]]+)\]/)[1]}})
        return n
    },
    createTreeWalker(el) {
        const it=[...el.walk()].filter(n=>n.nodeType===3).values()
        return {nextNode:()=>it.next().value}
    },
    createRange() {
        let owner
        return {selectNodeContents(node){owner=node.parentElement},getClientRects:()=>owner.getClientRects().map(b=>({...b,height:20,bottom:b.top+20}))}
    },
    elementFromPoint(x, y) {
        return covers.find(el=>{
            const s=getComputedStyle(el)
            const top = s.bottom ? window.innerHeight-parseFloat(s.height) : (parseFloat(s.top)||0)
            const at = s.position==='fixed' ? y : y+window.scrollY
            return at>=top && at<top+(parseFloat(s.height)||window.innerHeight) && x<(parseFloat(s.width)||window.innerWidth)
        }) || null
    }
}
function run(extract) {
    const before=root.serialize()
    // Snapshot independently so an attribute mutation cannot change both sides.
    const original=JSON.parse(JSON.stringify(before))
    const result=extract()
    process.stdout.write(JSON.stringify([original,result,root.serialize()]))
}
