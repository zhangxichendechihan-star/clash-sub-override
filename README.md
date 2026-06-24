# Clash 订阅节点覆写生成器

从一个 Clash/Mihomo `config.yaml` 订阅中提取完整的 `proxies` 节点，生成 Clash Verge Rev 等客户端可使用的 JavaScript 覆写脚本。脚本会：

- 将订阅节点加入目标配置的 `proxies`
- 将节点名追加到 `🚀 节点选择`（可自定义）策略组
- 自动跳过已经存在的同名节点和组内成员，重复执行不会重复追加
- 支持节点名前缀、包含筛选和排除筛选

## Linux 安装

要求 Python 3.9 或更高版本。

```bash
chmod +x scripts/install-linux.sh
./scripts/install-linux.sh
```

安装后的命令位于：

```text
.venv/bin/clash-sub-override
```

也可以手动安装：

```bash
python3 -m venv .venv
.venv/bin/pip install .
```

## 使用

直接从订阅 URL 生成：

```bash
.venv/bin/clash-sub-override \
  --source 'https://example.com/api/v1/client/subscribe?token=REPLACE_ME' \
  --output override.js
```

订阅 URL 通常含有密钥。为避免它出现在命令历史和进程参数中，建议使用环境变量：

```bash
export CLASH_SUBSCRIPTION_URL='https://example.com/api/v1/client/subscribe?token=REPLACE_ME'
.venv/bin/clash-sub-override --output override.js
```

给导入节点增加机场标识，并排除套餐信息节点：

```bash
.venv/bin/clash-sub-override \
  --source config.yaml \
  --prefix '[备用机场] ' \
  --exclude '剩余流量|到期|官网|套餐' \
  --output override.js
```

只导入香港和新加坡节点，并指定其他策略组：

```bash
.venv/bin/clash-sub-override \
  --source config.yaml \
  --include '香港|新加坡|HK|SG' \
  --group '手动选择' \
  --output override.js
```

查看所有参数：

```bash
.venv/bin/clash-sub-override --help
```

## 客户端配置

在支持 `function main(config) { ... }` 格式的 Clash JavaScript 覆写/脚本配置中，导入生成的 `override.js`，并把它应用到目标机场配置。

目标配置必须存在同名策略组，默认名称为 `🚀 节点选择`。如果实际名称不同，生成时使用 `--group` 指定。脚本找不到策略组时会报错，不会静默忽略。

生成文件包含节点密码等敏感信息，程序会将文件权限设置为仅当前用户可读写（`0600`）。不要提交到 Git 或公开分享。

## 定时更新

例如每 6 小时更新一次：

```cron
0 */6 * * * CLASH_SUBSCRIPTION_URL='https://example.com/subscribe?token=REPLACE_ME' /opt/clash-sub-override/.venv/bin/clash-sub-override -o /opt/clash/override.js
```

如果客户端不会自动重新加载覆写文件，还需要在定时任务后调用对应客户端的重载方式。

## 本地验证

```bash
python3 -m unittest discover -s tests -v
python3 -m clash_sub_override --source examples/config.yaml --output /tmp/override.js
node --check /tmp/override.js
```

