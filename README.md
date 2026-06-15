# 双人联机飞行棋

一个 Python 后端 + 原生前端的简化联机飞行棋示例。

## 功能

- 创建或加入房间。
- 每个房间最多只允许 2 名玩家。
- 后端为每名玩家生成不可猜测的玩家密钥。
- 前端把当前对局的玩家密钥保存到 Cookie：`ludo_player_key_<房间号>`。
- 轮流掷骰和移动棋子，掷到 6 可以让棋子起飞并继续行动。

## 运行

```bash
python -m pip install -r requirements.txt
python app.py
```

然后访问 <http://localhost:5000>。
