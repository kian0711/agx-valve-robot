"""Present the existing saved-pose actions in a compact toolbar."""
import re
from html.parser import HTMLParser


def compact_pose_layout(html):
    ids={'valveRecognitionPosition','valveRotationPosition','handleHorizontalPosition','handleVerticalPosition'}
    offsets=[0]
    for line in html.splitlines(keepends=True):offsets.append(offsets[-1]+len(line))

    class Cards(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=False);self.stack=[];self.spans=[]
        def at(self):
            row,col=self.getpos();return offsets[row-1]+col
        def handle_starttag(self,tag,attrs):
            if tag=='details':self.stack.append((dict(attrs).get('id'),self.at()))
        def handle_endtag(self,tag):
            if tag=='details' and self.stack:
                ident,start=self.stack.pop()
                if ident in ids:self.spans.append((start,self.at()+len('</details>'),ident))

    parser=Cards();parser.feed(html);spans=sorted(parser.spans)
    if {x[2] for x in spans}!=ids:raise ValueError('Saved-pose cards changed; compact layout cannot be applied')
    def element(tag,ident):
        pattern=rf'<{tag}\b[^>]*\bid="{ident}"[^>]*>'+(rf'.*?</{tag}>' if tag!='input' else '')
        match=re.search(pattern,html,re.S)
        if not match:raise ValueError('Missing saved-pose control: '+ident)
        return match.group()
    buttons=[]
    for ident,label in [('goValveRecognition','一键到阀门识别位置'),('goValveRotation','一键到旋转阀门的位置'),
                        ('goHandleHorizontal','一键回到按把手的位置（水平方向）'),('goHandleVertical','一键回到按把手的位置（垂直方向）'),('goInitial','一键回到初始位置')]:
        button=element('button',ident)
        button=re.sub(r'>[^<]*</button>$','>'+label+'</button>',button)
        buttons.append(button)
    speed=element('input','recognitionSpeedDeg');initial_speed=element('input','initialSpeed')
    detail_cards=[]
    for start,end,ident in spans:
        card=html[start:end]
        card=re.sub(r'^<details[^>]*>',f'<details id="{ident}" class="preset-detail">',card,count=1)
        card=re.sub(r'<div class="toolbar"[^>]*>.*?</div>','',card,flags=re.S)
        detail_cards.append(card)
    panel='''<style>
#savedPosePanel{margin:16px 0;padding:14px 16px;border:1px solid #e8e8ed;border-radius:12px;background:#fafafa}
.preset-heading{display:flex;align-items:center;gap:16px;justify-content:space-between;flex-wrap:wrap}.preset-heading h3{font-size:16px;margin:0}
.preset-speeds{display:flex;gap:16px;flex-wrap:wrap}.preset-speeds label{display:inline-flex;align-items:center;gap:6px;font-size:12px}
#savedPosePanel .preset-speeds input{width:78px!important;padding:6px 8px;min-height:32px}
.preset-buttons{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}#savedPosePanel .preset-buttons button{padding:8px 12px;font-size:13px;min-height:34px}
#savedPoseCompactStatus{margin:8px 0;font-size:12px}.preset-details>summary{cursor:pointer;font-size:12px;color:#6e6e73}
#savedPosePanel .preset-detail{margin:8px 0 0;padding:8px;border:0;border-top:1px solid #e8e8ed;border-radius:0;background:transparent}
#savedPosePanel .preset-detail p{margin:6px 0;font-size:12px}#savedPosePanel .preset-detail dl{gap:8px!important;margin:8px 0!important}
</style><section id="savedPosePanel"><div class="preset-heading"><h3>常用位置</h3><div class="preset-speeds"><label>作业位速度（°/s）'''+speed+'''</label><label>初始位速度（°/s）'''+initial_speed+'''</label></div></div><div class="preset-buttons">'''+''.join(buttons)+'''</div><p id="savedPoseCompactStatus" class="hint" role="status">选择位置即可规划并执行</p><details class="preset-details"><summary>查看位置详情与关节数据</summary>'''+''.join(detail_cards)+'''</details></section>'''
    chunks=[];cursor=0
    for index,(start,end,ident) in enumerate(spans):
        chunks.append(html[cursor:start])
        if index==0:chunks.append(panel)
        cursor=end
    chunks.append(html[cursor:]);html=''.join(chunks)
    for old in ('rotationSpeedDeg','handleHorizontalSpeed','handleVerticalSpeed'):
        html=html.replace("speed:'"+old+"'","speed:'recognitionSpeedDeg'")
    html=html.replace('let savedPosePending=false,savedPoseSequence=null','let savedPosePending=false,savedPoseSequence=null,savedPoseSelected=\'recognition\'',1)
    html=html.replace(" const controls=savedPoseControls[poseId];if(!controls)return;"," const controls=savedPoseControls[poseId];if(!controls)return;savedPoseSelected=poseId;")
    anchor="if(poseActive)document.querySelectorAll('.armJog"
    if anchor not in html:anchor="if(savedPose.active)document.querySelectorAll('.armJog"
    update="const selectedPreset=savedPoseControls[savedPose.active?savedPose.pose_id:savedPoseSelected]||savedPoseControls.recognition;document.getElementById('savedPoseCompactStatus').textContent=document.getElementById(selectedPreset.status).textContent;\n"
    if anchor not in html:raise ValueError('Saved-pose status hook changed')
    html=html.replace(anchor,update+anchor,1)
    return html
