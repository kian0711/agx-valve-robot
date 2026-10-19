# 知识库、模板、函数接口

## 基础地址

- `http://<host>:8888/api/nav`

## 知识库

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/kb` | 知识库列表 |
| `POST` | `/kb` | 创建知识库 |
| `GET` | `/kb/{kb_id}` | 知识库详情 |
| `PUT` | `/kb/{kb_id}` | 更新知识库 |
| `DELETE` | `/kb/{kb_id}` | 删除知识库 |

### 创建知识库

```json
{
  "name": "设备知识",
  "description": "设备说明",
  "content": "这里是知识库正文"
}
```

## 模板

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/templates` | 模板列表 |
| `POST` | `/templates` | 创建模板 |
| `GET` | `/templates/{template_id}` | 模板详情 |
| `DELETE` | `/templates/{template_id}` | 删除模板 |
| `PUT` | `/templates/{template_id}/program` | 保存模板程序 |
| `POST` | `/templates/generate` | 从模板生成任务 |

### 创建模板

```json
{
  "name": "巡检模板",
  "description": "通用巡检流程"
}
```

### 从模板生成任务

```json
{
  "template_id": 1,
  "task_name": "今日巡检任务",
  "task_description": "由模板生成"
}
```

## 函数 / 巡检点

以下两组路径为兼容别名，共用同一份数据：

- `/functions/*`
- `/inspection_points/*`

| Method | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/functions` 或 `/inspection_points` | 列表 |
| `POST` | `/functions` 或 `/inspection_points` | 创建 |
| `GET` | `/functions/{function_id}` 或 `/inspection_points/{function_id}` | 详情 |
| `DELETE` | `/functions/{function_id}` 或 `/inspection_points/{function_id}` | 删除 |
| `PUT` | `/functions/{function_id}/program` 或 `/inspection_points/{function_id}/program` | 保存程序 |

### 创建函数

```json
{
  "name": "表计拍照检查"
}
```

## 常见错误

- `400`：缺少 `name`、`template_id`、`task_name` 或 `program`
- `404`：知识库、模板或函数不存在
- `500`：保存或生成失败

## curl 示例

### 创建知识库

```bash
curl -X POST "http://<host>:8888/api/nav/kb" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "设备知识",
    "description": "设备说明",
    "content": "这里是知识库正文"
  }'
```

### 查询模板列表

```bash
curl "http://<host>:8888/api/nav/templates" \
  -H "Authorization: Bearer <token>"
```

### 从模板生成任务

```bash
curl -X POST "http://<host>:8888/api/nav/templates/generate" \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "template_id": 1,
    "task_name": "今日巡检任务",
    "task_description": "由模板生成"
  }'
```
