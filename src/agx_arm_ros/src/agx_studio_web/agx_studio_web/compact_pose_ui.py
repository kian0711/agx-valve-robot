"""Present the existing saved-pose actions in a compact toolbar."""
from agx_studio_common.static_resources import static_text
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
                        ('goHandleHorizontal','一键回到按把手的位置（水平方向）'),('goHandleVertical','一键回到按把手的位置（垂直方向）'),('goInitial','回初始位置 · 可直接点动'),('goStow','关机前收纳 · 4°/s')]:
        button=element('button',ident)
        button=re.sub(r'>[^<]*</button>$','>'+label+'</button>',button)
        if ident=='goHandleVertical':
            button=button.replace('<button ', '<button type="button" ', 1)
        buttons.append(button)
    speeds=''.join('<label>'+label+'（°/s）'+element('input',ident)+'</label>'
                   for ident,label in [('recognitionSpeedDeg','识别位'),('rotationSpeedDeg','旋转位'),
                                       ('handleHorizontalSpeed','水平把手位'),('handleVerticalSpeed','垂直把手位'),
                                       ('initialSpeed','初始位')])
    detail_cards=[]
    for start,end,ident in spans:
        card=html[start:end]
        card=re.sub(r'^<details[^>]*>',f'<details id="{ident}" class="preset-detail">',card,count=1)
        card=re.sub(r'<div class="toolbar"[^>]*>.*?</div>','',card,flags=re.S)
        detail_cards.append(card)
    panel=static_text('compact_pose_ui-1.html', 'agx_studio_web')+speeds+'''</div></div><p class="hint">各位置速度独立设置，修改一项不会改变其他动作。</p>'''+static_text('custom_pose_ui-1.html', 'agx_studio_web')+'''<details><summary>系统预设位置</summary><div class="preset-buttons">'''+''.join(buttons)+'''</div><p id="savedPoseCompactStatus" class="hint" role="status">选择位置即可规划并执行</p><details class="preset-details"><summary>查看位置详情与关节数据</summary>'''+''.join(detail_cards)+'''</details></details></section>'''
    chunks=[];cursor=0
    for index,(start,end,ident) in enumerate(spans):
        chunks.append(html[cursor:start])
        if index==0:chunks.append(panel)
        cursor=end
    chunks.append(html[cursor:]);html=''.join(chunks)
    html=html.replace('let savedPosePending=false,savedPoseSequence=null','let savedPosePending=false,savedPoseSequence=null,savedPoseSelected=\'recognition\'',1)
    html=html.replace(" const controls=savedPoseControls[poseId];if(!controls)return;"," const controls=savedPoseControls[poseId];if(!controls)return;savedPoseSelected=poseId;")
    anchor="if(poseActive)document.querySelectorAll('.armJog"
    if anchor not in html:anchor="if(savedPose.active)document.querySelectorAll('.armJog"
    update=static_text('compact_pose_ui-2.html', 'agx_studio_web')
    if anchor not in html:raise ValueError('Saved-pose status hook changed')
    html=html.replace(anchor,update+anchor,1)
    return html
