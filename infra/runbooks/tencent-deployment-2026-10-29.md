# 腾讯云部署记录

此页保留版本与操作顺序。主机地址、证书位置、备份清单、内部服务和恢复命令由运维单独保管。

## 2026-12-24 创作计价与支付

- [计价规则](../../docs/创作计价与后续待办-2026-12-24.md)对应迁移 0040，调价时核对当前版本。回退前先核对在途任务与最新账务，不覆盖历史价格或订单。
- [支付宝发布记录](../../docs/verification/alipay-control-2026-12-24.md)对应迁移 0039，发布时未启用收款。新版本上线前需按[商户配置说明](../../docs/alipay-desktop.md)执行 0041 并完成验证。

## 2026-12-23 域名与 HTTPS

主域名及 www 使用 HTTPS，HTTP 跳转时保留路径和查询。登录 Cookie 保持 Secure，API 只允许已批准来源。证书需在到期前续签。首页采用[独立分流配置](../feima-domain-home.conf)，业务首页保留在 `/home`。配置模板中的旧业务来源须与部署现场核对。

## 发布和恢复

发布前备份配置、数据库和静态入口，验证备份可恢复。先复制带哈希的资源，再原子替换入口。变更代理前先检查语法，平滑加载后复核 HTTPS、登录、首页和 API 就绪状态。回退只恢复本次变更，避免覆盖后续发布和新增数据。

## 历史验证

- [domain-home-2026-12-23](../../docs/verification/domain-home-2026-12-23.md)
- [standalone-homepage-805-deployment-2026-11-04](../../docs/verification/standalone-homepage-805-deployment-2026-11-04.md)
- [homepage-photo-v3-deployment-2026-11-03](../../docs/verification/homepage-photo-v3-deployment-2026-11-03.md)
- [homepage-lightfield-deployment-2026-11-03](../../docs/verification/homepage-lightfield-deployment-2026-11-03.md)
- [web-deployment-2026-11-03](../../docs/verification/web-deployment-2026-11-03.md)
- [auth-deployment-2026-10-31](../../docs/verification/auth-deployment-2026-10-31.md)
- [auth-motion-deployment-2026-11-01](../../docs/verification/auth-motion-deployment-2026-11-01.md)
