# 文辞AI × 看板系统 OAuth 2.0 对接问题说明

> 本文档面向**看板开发团队**，说明文辞AI在对接 OAuth 登录时传递了哪些参数、完整流程是什么、以及当前遇到的问题。

---

## 一、我们传递的参数

### 步骤1：跳转到看板授权地址

文辞AI 引导用户浏览器跳转到以下地址：

```
http://192.168.0.5:8080/oauth/authorize?clientId=wenci&redirectUri=http://localhost:8080/mock/client/callback
```

| 参数 | 值 | 说明 |
|------|----|------|
| `clientId` | `wenci` | 看板侧注册的 OAuth 客户端 ID |
| `redirectUri` | `http://localhost:8080/mock/client/callback` | 授权成功后，看板应将用户重定向回此地址，并附带 `code` 参数 |

### 步骤2：用 code 换取 accessToken

看板回调后，文辞AI 后端发起服务器间请求：

```
POST http://192.168.0.5:8080/oauth/token
```

| 参数 | 值 |
|------|----|
| `clientId` | `wenci` |
| `clientSecret` | `AE9B82B813A98862200998638D98524C` |
| `code` | 看板回调时携带的授权码 |

### 步骤3：用 accessToken 获取用户信息

```
GET http://192.168.0.5:8080/oauth/userinfo?accessToken=xxx
```

> **步骤2和步骤3我们已经测试通过，接口返回格式正确，没有问题。**

---

## 二、问题描述：登录后跳不回来

### 复现步骤

1. 用户在无痕浏览器打开文辞AI（`http://localhost:8080`）
2. 文辞AI 检测未登录，浏览器跳转到：
   ```
   http://192.168.0.5:8080/oauth/authorize?clientId=wenci&redirectUri=http://localhost:8080/mock/client/callback
   ```
3. 看板检测用户未登录，显示登录页 ✅
4. 用户输入账号密码，登录成功 ✅
5. ❌ **登录成功后，浏览器跳转到 `http://192.168.0.5:8080/index`（看板首页），没有回到文辞AI**

### 期望的行为

登录成功后，看板应该：
1. 回到 `/oauth/authorize` 继续处理 OAuth 授权请求
2. 签发授权码 `code`
3. 重定向到我们传的 `redirectUri`，即：
   ```
   http://localhost:8080/mock/client/callback?code=AUTH_CODE_XXX
   ```

### 实际的行为

登录成功后，看板直接跳转到了自己的首页 `/index`，**OAuth 授权流程中断**，没有签发 code，也没有重定向回文辞AI。

---

## 三、问题原因分析

看板的 `/oauth/authorize` 端点在检测到用户未登录时，跳转到了登录页，但**没有保存 OAuth 授权请求的状态**（clientId、redirectUri）。

导致用户登录成功后，看板不知道"之前有一个 OAuth 授权请求还没完成"，就直接跳到了默认首页 `/index`。

```
当前流程（有问题）：

/oauth/authorize（未登录）
  → /login              ← 没有携带 OAuth 参数
  → 用户登录成功
  → /index              ← 直接去首页，OAuth 流程丢失
```

```
正确流程（期望）：

/oauth/authorize（未登录）
  → /login?returnUrl=/oauth/authorize?clientId=wenci&redirectUri=xxx   ← 携带 OAuth 参数
  → 用户登录成功
  → /oauth/authorize?clientId=wenci&redirectUri=xxx   ← 回到 OAuth 流程
  → 签发 code
  → 重定向到 redirectUri?code=xxx                     ← 回到文辞AI
```

---

## 四、补充说明

### 已登录用户没有问题

当用户**已经登录看板**（浏览器有看板 cookie）时，直接访问：

```
http://192.168.0.5:8080/oauth/authorize?clientId=wenci&redirectUri=http://localhost:8080/mock/client/callback
```

看板可以**正常签发 code 并重定向回文辞AI**，OAuth 流程完整。

**问题仅出现在：用户未登录 → 需要经过登录页 → 登录后无法回到 OAuth 流程的场景。**

### 需要看板侧修复

在 `/oauth/authorize` 跳转到登录页时，请将 OAuth 请求的参数（clientId、redirectUri）保存到 Session 或 URL 参数中，登录成功后回到 `/oauth/authorize` 继续完成授权流程。

---

*文档更新日期：2026-05-06*
