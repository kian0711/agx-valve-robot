from pathlib import Path
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
ROOT=Path(__file__).resolve().parents[1]; A=ROOT/'assets'; OUT=ROOT/'HRS机器人网页控制_新手操作手册_v1.1_宋体新罗马.docx'
doc=Document(); sec=doc.sections[0];sec.page_width=Cm(21);sec.page_height=Cm(29.7);sec.top_margin=Cm(1.65);sec.bottom_margin=Cm(1.65);sec.left_margin=Cm(1.8);sec.right_margin=Cm(1.8);sec.header_distance=Cm(.7);sec.footer_distance=Cm(.7)
for name in ['Normal','Title','Subtitle','Heading 1','Heading 2','Heading 3','Caption']:
 st=doc.styles[name];st.font.name='Times New Roman';st._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体');st.font.color.rgb=RGBColor(0,0,0)
normal=doc.styles['Normal'];normal.font.size=Pt(11);normal.paragraph_format.line_spacing=1.15;normal.paragraph_format.space_after=Pt(7)
for name,size in [('Title',28),('Subtitle',14),('Heading 1',20),('Heading 2',13),('Heading 3',11.5)]:
 st=doc.styles[name];st.font.size=Pt(size);st.paragraph_format.space_before=Pt(10);st.paragraph_format.space_after=Pt(8)
doc.styles['Caption'].font.size=Pt(9);doc.styles['Caption'].font.color.rgb=RGBColor.from_string('59616B')
foot=sec.footer.paragraphs[0];foot.alignment=WD_ALIGN_PARAGRAPH.RIGHT;r=foot.add_run('HRS 新手操作手册  |  2026年11月3日  |  ');r.font.size=Pt(8)
f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),'PAGE');foot._p.append(f)
head=sec.header.paragraphs[0];head.text='HRS 机器人网页控制';head.style='Caption';head.runs[0].font.color.rgb=RGBColor(0,0,0)
doc.core_properties.title='HRS机器人网页控制新手操作手册';doc.core_properties.subject='首次操作培训与现场速查';doc.core_properties.author='HRS';doc.core_properties.keywords='机器人 操作手册 新手 网页控制'
def p(text='',style=None,bold=False):
 x=doc.add_paragraph(style=style);r=x.add_run(text);r.bold=bold;return x
def h(text):return p(text,'Heading 2')
def page(title):
 x=p(title,'Heading 1');x.paragraph_format.page_break_before=True
def step(n,title,text):
 x=p();x.add_run(f'{n}  {title}  ').bold=True;x.add_run(text)
def note(title,text):
 x=p();x.paragraph_format.space_before=Pt(6);x.paragraph_format.space_after=Pt(10);pr=x._p.get_or_add_pPr();shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'FFF2E2');pr.append(shade);x.add_run(title+'  ').bold=True;x.add_run(text)
def image(name,width,caption):
 x=doc.add_paragraph();x.alignment=WD_ALIGN_PARAGRAPH.CENTER;x.paragraph_format.keep_with_next=True;x.paragraph_format.space_after=Pt(3);run=x.add_run();pic=run.add_picture(str(A/name),width=Cm(width));pic._inline.docPr.set('descr',caption);p(caption,'Caption')
def table(headers,rows,widths):
 t=doc.add_table(rows=1,cols=len(headers));t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
 pr=t._tbl.tblPr;b=OxmlElement('w:tblBorders')
 for side in ('top','left','bottom','right','insideH','insideV'):
  e=OxmlElement('w:'+side);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'4');e.set(qn('w:color'),'D9D9D9');b.append(e)
 pr.append(b)
 for i,txt in enumerate(headers):t.rows[0].cells[i].text=txt
 for row in rows:
  c=t.add_row().cells
  for i,txt in enumerate(row):c[i].text=str(txt)
 for ri,row in enumerate(t.rows):
  rowpr=row._tr.get_or_add_trPr();rowpr.append(OxmlElement('w:cantSplit'))
  if ri==0:rowpr.append(OxmlElement('w:tblHeader'))
  for ci,c in enumerate(row.cells):
   c.width=Cm(widths[ci]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
   cp=c._tc.get_or_add_tcPr();sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'303B49' if ri==0 else ('F4F6F8' if ri%2==0 else 'FFFFFF'));cp.append(sh)
   mar=OxmlElement('w:tcMar')
   for side in ('top','left','bottom','right'):
    e=OxmlElement('w:'+side);e.set(qn('w:w'),'90');e.set(qn('w:type'),'dxa');mar.append(e)
   cp.append(mar)
   for par in c.paragraphs:
    par.paragraph_format.space_after=Pt(3);par.paragraph_format.space_before=Pt(3);par.paragraph_format.line_spacing=1.05
    for r in par.runs:r.font.size=Pt(10);r.bold=ri==0;r.font.color.rgb=RGBColor.from_string('FFFFFF' if ri==0 else '20252B')
 doc.add_paragraph().paragraph_format.space_after=Pt(2)
 return t
# 1
p('HRS机器人网页控制','Title');p('新手操作手册','Title');p('首次上手培训与现场速查','Subtitle');p('适用对象  第一次使用本设备网页控制台的操作人员');p('版本  V1.1    日期  2026年11月3日')
image('00_flow.png',17.2,'操作顺序示意  先确认设备和现场状态，再执行下一步。')
h('先记住这四件事')
step(1,'使能不等于回位','使能会让电机上力；不要在手处于夹点、负载没有可靠支撑时使能或失能。')
step(2,'恢复控制不等于回初始位','先解除控制阻塞并确认就绪，再单独执行“回到初始位置”。')
step(3,'网页停止不等于实体急停','画面冻结、失联或实际不停时，使用现场实体急停；不要只等网页响应。')
step(4,'先学空载操作','首次操作应由熟悉设备的人员陪同。接触阀门、负载作业和导航任务需另有现场批准。')
h('快速查阅')
p('现场准备与状态判断  第2—4页\n基本控制与异常恢复  第5—7页\n网络 底盘与画面  第8—10页\n旋转电机与收工交接  第11—13页')
p('界面图用于识别按钮和提示，不代表机器人此刻已就绪。若现场界面、设备配置或指令含义与本手册不一致，先停止并联系维护人员。','Caption')
#2
page('01 操作前先检查现场')
step(1,'确认急停','知道实体急停在哪里、谁负责按下；保持伸手可及。不要用测试运动的方法验证急停。')
step(2,'清空运动范围','人员、线缆、工具不得处于机械臂、末端机构或底盘的运动区域。不要把手放在关节夹点。')
step(3,'检查负载与姿态','固定工件和末端工具；承托可能下坠的负载。底盘应处于厂家允许的稳定姿态，并停止导航。')
step(4,'确认电源与通信','确认电源、连接线和急停链路正常。出现低电量提醒时先安全停止，再按现场规定充电。')
step(5,'分清操作权限','只使用已批准的位置、速度和任务参数；不要自行修改关节限位、开机目标、驱动参数或故障保护。')
image('02_arm_buttons.png',17.2,'图1 机械臂工作台按钮示例  红色按钮并不都表示“停止”，操作前先读名称。')
h('这几个按钮不能混用')
table(['按钮','作用与注意事项'],[['停止运动','请求结束当前运动。必须继续看反馈并观察实体是否停稳；它不是硬件急停。'],['实体急停','异常运动、网页失联或人员有危险时使用。解除前需排除危险，由现场负责人确认。'],['失能','让电机退出使能；可能失去保持力。不是常规“停止”按钮。'],['进入拖动示教','进入人工拖动模式。需先可靠承托、停稳，并按现场培训方法操作。'],['一键恢复控制','尝试恢复可操作状态；必要时会向限位内侧移动，不是只刷新页面。']],[4.4,13])
note('不确定就先停止','不要通过连续点击不同按钮来猜测哪一个能恢复。记录提示、保持现场安全，再按第7页处理。')
#3
page('02 连接网页并登录')
p('优先使用现场已确认可用的连接方式。四种入口均使用 HTTP 80 端口，不需要在地址后追加其他端口。')
table(['连接方式','控制台地址','使用前提'],[['Jetson热点','http://10.42.0.1/studio','连接 hrs_dog；提示“无互联网”时保持连接'],['同一Wi-Fi','http://10.82.176.156/studio','本次核对的地址；换网或重新分配后可能变化'],['网线直连','http://192.168.123.99/studio','电脑与设备有线连接，网段由管理员配置'],['蒲公英','http://172.16.1.238/studio','电脑或平板已加入同一蒲公英组网']],[3,8,6.4])
step(1,'打开地址','使用浏览器地址栏输入地址，不要把地址填进搜索框。先确认登录页能打开。')
step(2,'输入账号','账号为 HRS-Dog-Arm。密码由现场管理员提供；本手册不公开流转密码。')
step(3,'确认进入控制台','登录成功后进入工作台。切换访问地址或会话过期时，按页面提示重新登录。')
image('01_login_form.png',6.3,'图2 登录表单示例  输入账号和管理员提供的密码。')
note('拔网线前先验证','先用新连接方式打开控制页并确认能读取状态，再拔网线。连接热点后，原有线地址不能继续使用。')
#4
page('03 开机后先看状态')
p('按现场规定给底盘、Jetson和机械臂上电。系统配置为开机自动准备并回到保存的初始位置；启动可能涉及运动，人员应提前离开运动范围。不要用反复点使能来催促启动。')
image('03_status.png',17.2,'图3 状态栏示例  同时核对界面和实体状态。')
table(['检查项','可以继续的表现','异常时怎么做'],[['反馈','在线，且持续更新','离线、过期或卡住时不发运动'],['驱动','正常，故障码为0','急停或其他异常先处理原因'],['控制模式','正常轨迹控制通常显示模式1','示教或其他模式未确认时不执行位置任务'],['规划','显示就绪','等待启动；持续未就绪时联系维护'],['运动状态','空闲，无停止待确认','等待实际停稳，不叠加动作'],['开机回位','显示回位已核验或到位确认','未完成时先恢复，不开始底盘导航'],['现场','路径无障碍，负载与底盘稳定','任何不安全条件都暂停操作']],[3.1,6.8,7.5])
h('第一次开机的操作顺序')
step(1,'只看状态','打开页面后观察反馈和机械臂，等待启动与开机回位结果。')
step(2,'再确认就绪','页面正常但设备实际有异响、碰撞、下坠或不受控运动，仍按异常处理。')
step(3,'必要时恢复','驱动正常且停止已确认时，可点击一次“一键恢复控制”；过程结束后再核验状态。')
note('当前功能边界','“失能／拖动后同时超限、急停或停止未确认”的完整一键恢复尚未验证可靠。此类情况应由维护人员协助，不要求新手自行软件复位或改限位。')
#5
page('04 机械臂微调和常用位置')
h('微调的基本方法')
step(1,'先确认控制就绪','没有正在执行的任务，反馈新鲜，人员离开运动范围。使用现场批准的低速设置。')
step(2,'一次只试一个方向','短按一个方向键，观察实际运动方向是否与预期一致。坐标方向与观察视角可能不同，不要凭屏幕左右猜测。')
step(3,'松开即检查停止','松开按键后观察实体停稳。不要用拖动屏幕、切换浏览器或断网代替停止。异常时用“停止运动”，仍移动则使用实体急停。')
image('15_jog_flow.png',17.2,'图4 微调操作示意  绝对坐标输入与方向点动不同，需另行培训。')
h('使用已保存位置')
image('04_common_positions.png',16.8,'图5 常用位置示例  画面中的速度是配置示例，不是所有工况的安全建议。')
p('确认目标名称、当前姿态、周围空间和速度后，只点一次目标按钮。等待结果，不连续点击多个位置。按钮灰色或提示超限时，先按第7页恢复。')
note('不要随便输入坐标','本手册不提供通用XYZ安全值。绝对位置、末端姿态、规划预览和现场避障须按已验证任务操作。')
#6
page('05 回开机初始位置和拖动示教')
h('回到开机初始位置')
step(1,'停止其他动作','松开点动键，停止当前任务和底盘导航，确认实际停稳。')
step(2,'先恢复控制','若提示超限、规划未就绪或恢复未完成，先处理控制状态；不要直接重复点击回位。')
step(3,'点击初始位按钮','确认运动空间安全后，点击常用位置中的“一键回到初始位置”。只点一次。')
step(4,'核验结果','等待“已核验到达初始位置”等实际到位结果，并观察实体姿态。服务启动、使能成功或按钮点击成功，都不等于已到位。')
image('05_recovery_guide.png',15.1,'图6 页面内的恢复说明  恢复控制和回初始位是两个步骤。')
h('需要拖动示教时')
p('先可靠承托并停止运动，再按现场培训方法进入拖动示教。不要在普通使能状态硬掰关节。结束后停止拖动、让手离开夹点，再退出示教并等待控制器对齐。若反馈越限或出现急停，按第7页处理。')
note('初始位不是全零位','“开机初始位置”是系统保存并校验的位置。不要把七个关节手动输入为0来代替回初始位，也不要自行覆盖保存位置。')
#7
page('06 超限和停止异常怎么处理')
p('普通操作者只进行页面允许、现场条件满足的恢复。超限提示不意味着可以拖拽越过限位；“恢复控制”也不等于可以跳过急停或停止确认。')
table(['看到的提示','你应当做什么'],[['靠近限位或轻微超限，驱动正常','停止拖动和其他动作，确认现场安全后点击一次“一键恢复控制”；等待真实反馈确认，再重新点击原动作。'],['自动回退超过5秒或恢复失败','先观察实际是否停稳，保留错误信息。不要连续重试、提高速度或修改限位。需要维护人员判断失败阶段。'],['停止尚未确认','不再提交运动。若实体仍移动，立即使用实体急停；若已停但提示不消失，联系维护人员检查回执和反馈。'],['驱动显示急停','检查实体急停是否被按下。先消除危险，再由现场负责人确认恢复；不是直接反复点使能。'],['失能／拖动后多个关节超限','用可靠支撑保持安全，停止人工拖动。由维护人员核验恢复范围，再进行受控内收和规划回位。'],['反馈离线或过期','停止操作，检查供电、连接和网页状态。不凭缓存画面或旧提示判断设备安全。'],['位置动作完成后又离开目标','重新核对当前位置和任务需求；上次完成记录不代表当前仍在目标位置。']],[5.1,12.3])
h('向维护人员提供这四项')
step(1,'完整提示','拍下状态栏、错误文字和你点击的按钮，不只描述“不能动”。')
step(2,'前一步操作','说明是否刚失能、拖动、切换网络、按停止或急停。')
step(3,'实体情况','说明是否仍在移动、是否接触阀门或负载、周围是否有人。')
step(4,'访问入口','提供正在使用的网页IP，说明热点、Wi-Fi、网线或蒲公英。')
note('维护人员的处理范围','必要的软件复位、受控内收、控制器重建和限位配置核查，不交给第一次操作人员通过终端命令完成。禁止用清除提示代替真实停稳和到位核验。')
#8
page('07 配置WiFi和远程连接')
p('进入网络设置页：在当前设备地址后使用 /network。例如连接Jetson热点时打开 http://10.42.0.1/network。')
image('09_network.png',15.5,'图7 Wi-Fi设置示例  切换外部网络时，控制页可能短暂断开。')
step(1,'先停止机器人任务','确认机械臂和底盘已停稳，再配网；不要边移动边换网。')
step(2,'扫描并选择网络','使用外部Wi-Fi接口 wlan0，选择现场指定网络并输入密码。不要把控制热点当作外部上网网卡使用。')
step(3,'提交一次连接','需要下次自动连接时保留保存选项。只提交一次，观察连接状态。')
step(4,'等待实际结果','页面的45秒倒计时是预计值，不保证倒数结束就成功。以连接成功和IP反馈为准。')
step(5,'重新进入网页','热点短暂断开时重新连接 hrs_dog，使用10.42.0.1访问。外部Wi-Fi地址变化后使用新IP。')
note('远程控制的前提','蒲公英需要同组网。远程画面可能延迟，现场必须有人观察实体并可操作急停；不要仅靠视频判断已停稳。')
#9
page('08 底盘和云台的基本操作')
image('13_chassis_example.png',15.8,'图8 底盘方向键示意  来自界面结构；灰色按钮与等待提示不代表当前设备状态。')
h('底盘手动移动')
step(1,'先完成机械臂收纳核验','机械臂达到已批准的行走收纳姿态，负载固定，底盘无导航任务，地面和运动范围已确认。')
step(2,'确认底盘连接与姿态','页面底盘已连接。站立／坐下须按厂家与现场培训要求进行，周围不能有人或物处于腿部运动区。')
step(3,'使用批准的低速','按住一个方向键移动，松开后确认实际停止。方向或状态异常时立即停，不尝试连续按多个方向。')
step(4,'需要结束时停稳','松开方向键并按需点击底盘停止。网络中断时仍应现场观察；失联自动停止不能替代实体急停。')
h('云台画面与角度')
p('云台方向按钮与机械臂方向按钮是不同设备的控制。只在镜头、线缆和周边空间允许时做小幅调整。新手不要修改“开机位”、保存位置或自动回中设置。')
note('高级作业另行培训','地图定位、导航队列、连续阀门作业和多设备联动不属于首次上手练习。未完成现场培训，不从网页发起这些任务。')
#10
page('09 画面异常和低电量')
h('画面不动或显示相机暂不可用')
step(1,'先判断是否只坏了画面','如果状态栏也停止更新，先按网络异常处理，不继续运动。')
step(2,'保持设备停稳后重开页面','确认登录有效，刷新一次；必要时关闭该页后重新进入。不要同时打开很多控制页。')
step(3,'仍无画面时联系维护','提供网页IP和截图。相机服务、相机电源或上游接口故障，通常不能靠反复刷新恢复。不要重启整台机器人来碰运气。')
p('云台预览曾实测约1.2—1.4秒取到一帧，网络和上游服务会改变这个时间。页面“请求耗时”不是从现实动作到屏幕显示的完整延迟；黑屏、旧帧和正常画面都不能代替现场观察。')
h('低电量提醒')
image('12_battery.png',13.6,'图9 低电量提示示例  点“知道了”只关闭提示，不会恢复电量。')
p('页面配置为电量低于20%提醒充电。出现提醒后，停止新增任务，按现场负责人要求安全结束当前作业、停稳并充电。充电连接、关机顺序和电池操作按设备说明执行，不由本手册替代。')
h('触控时出现复制菜单')
p('控制区域已增加防长按误选处理。输入框仍允许复制粘贴。若浏览器仍弹菜单，先松开操作并确认实体停稳，再关闭菜单、刷新控制页。不要把长按菜单当作按钮仍被按住或已停止的依据。')
#11
page('10 独立旋转电机怎么用')
p('电机页面与七轴机械臂控制是不同入口。先确认当前连接的是指定电机、工具已固定、阀门和负载允许旋转；首次操作只在现场批准的空载条件下验证。')
image('11_motor_task.png',15.3,'图10 旋转任务区域示例  任务参数是已保存配置，不是任意阀门都适用的安全值。')
step(1,'连接和参数核对','确认连接与反馈正常、参数已核对、故障为0，才进入下一步。按钮灰色时不要绕过前置条件。')
step(2,'使能后仍要单独执行','确认安全条件后点击使能；使能不会自动执行目标旋转任务。确认参数，再点击执行一次。')
step(3,'结束时观察实体','到达停止条件后观察实际停止。立即停止／待机可能释放力矩，不保持阀门位置，提前防止负载反转或坠落。')
#12
page('11 任务参数如何理解')
p('下表是制作手册时页面读取到的默认配置，用来帮助识别字段。操作前必须由负责人按电机、减速器、工具和具体阀门核定，不能把默认值当成通用允许负载。')
table(['字段','示例默认值','含义'],[['停止方式','按实际圈数旋转','以实际反馈圈数作为本任务主要停止条件'],['方向','正转','方向要先在批准的空载条件下验证'],['设定转速','10 rpm','目标转速，实际值受设备能力与负载影响'],['最长时间','120秒','用于任务时间限制，不意味着可以无人看守'],['目标圈数','5.001圈','按减速器输出轴反馈累计'],['停止扭矩','20.001 Nm','达到设定扭矩时停止；不是硬件绝对扭矩上限'],['速度环Kd','2.001','控制参数，普通操作者不凭感觉调整']],[4,4.1,9.3])
note('不能靠加扭矩解决卡住','采样与减速可能产生超调。遇到不转、堵转、异响或阀门已到止点，应停止并查原因，不要不断提高停止扭矩或重复执行。')
h('机械臂位置速度与电机转速不同')
p('常用位置中的作业位速度、初始位速度以 °/s 表示；独立旋转电机使用 rpm。不要把两个页面的数值混用。截图中的30°/s、10°/s或10 rpm只用于辨认字段，实际任务以批准参数为准。')
h('填写参数的顺序')
step(1,'先确认任务','要旋转哪个机构、什么方向、停止条件是什么。')
step(2,'再确认允许值','把任务卡与页面值逐项核对，尤其是圈数、时间和停止扭矩。')
step(3,'最后执行一次','观察反馈和实体，不因页面显示“请求成功”就离开。')
#13
page('12 收工和首次上手确认')
h('收工操作')
step(1,'停止作业','结束任务，松开所有方向键，停止底盘导航，确认实际停稳。')
step(2,'回到规定姿态','控制正常且路径安全时，回到已批准的初始位／收纳位，并核验到位。异常时不要强行回位。')
step(3,'处理负载和失能','先可靠承托或解除负载，再按现场规定失能。失能不是用来急停运动的常规手段。')
step(4,'按现场顺序关机充电','确认没有未结束任务，再按设备说明进行关机、断电或充电；不要直接拔电代替停止。')
step(5,'交接异常','记录故障提示、最近操作、未完成任务和实际姿态。不要只说“已经好了”。')
h('首次培训确认表')
table(['操作者需要能独立说明','确认'],[['能找到并正确使用实体急停','□ 已确认'],['能区分停止运动、失能和拖动示教','□ 已确认'],['能选择网络入口并登录','□ 已确认'],['能读取反馈、驱动、模式、规划和停止状态','□ 已确认'],['知道先恢复控制再回初始位','□ 已确认'],['知道超限、急停、停止未确认时不能反复提交动作','□ 已确认'],['能说明任务参数由谁批准，哪些参数不能自行改','□ 已确认'],['知道低电量、无画面和失联时如何停止并联系维护','□ 已确认']],[13.5,3.9])
p('操作者 ____________________    培训／现场负责人 ____________________')
p('设备或现场编号 ____________________    日期 ____________________')
note('保留现场联系信息','维护联系人 ____________________    联系方式 ____________________')
# Remove inherited decorative paragraph borders and subtitle italics.
for st in doc.styles:
 for b in list(st.element.iter(qn('w:pBdr'))):b.getparent().remove(b)
doc.styles['Subtitle'].font.italic=False
for par in doc.paragraphs:
 for b in list(par._p.iter(qn('w:pBdr'))):b.getparent().remove(b)
# Explicit bilingual font mapping, including all styles and header/footer runs.
for root in [doc.styles.element,doc.element,sec.header._element,sec.footer._element]:
 for fonts in root.iter(qn('w:rFonts')):
  for key in ('asciiTheme','hAnsiTheme','eastAsiaTheme','cstheme','csTheme'):
   fonts.attrib.pop(qn('w:'+key),None)
  fonts.set(qn('w:ascii'),'Times New Roman');fonts.set(qn('w:hAnsi'),'Times New Roman')
  fonts.set(qn('w:eastAsia'),'宋体');fonts.set(qn('w:cs'),'Times New Roman');fonts.set(qn('w:hint'),'default')
doc.save(OUT);print(OUT)
