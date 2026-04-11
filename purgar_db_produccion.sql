-- ============================================================
--  PURGAR BASE DE DATOS - kouxinator (MySQL / phpMyAdmin)
--
--  CONSERVA (no se tocan):
--    · produccion_modelo / produccion_taller  ← datos maestros
--    · auth_user / auth_group / usuarios_*    ← usuarios y roles
--    · ventas_estadopedido / metodopago /
--      canalventa / esquemapreciocanal        ← tablas de referencia
--    · fiscal_alicuotaiva / jurisdiccion      ← tablas de referencia
--    · fiscal_configuracionfiscal             ← config singleton
--    · produccion_configuracionsistema /
--      produccion_configuraciongsheets        ← config singletons
--    · notificaciones_configuracionalerta     ← config singleton
--    · django_migrations / content_type /
--      auth_permission                        ← infraestructura Django
--
--  TRUNCA: datos operativos/transaccionales y sus historiales.
-- ============================================================
--  ADVERTENCIA: Esta operación es IRREVERSIBLE.
--               Hacer backup antes de ejecutar.
-- ============================================================

SET FOREIGN_KEY_CHECKS = 0;
SET UNIQUE_CHECKS = 0;

-- ── Auditoria ──────────────────────────────────────────────
SET FOREIGN_KEY_CHECKS = 0;
DELETE FROM `auditoria_registroauditoria`;
ALTER TABLE `auditoria_registroauditoria` AUTO_INCREMENT = 1;

-- ── Sesiones y log de admin (no son datos funcionales) ─────
DELETE FROM `django_admin_log`;
ALTER TABLE `django_admin_log` AUTO_INCREMENT = 1;
DELETE FROM `django_session`;
ALTER TABLE `django_session` AUTO_INCREMENT = 1;

-- ── Fiscal (ORDEN CORRECTO: hijas primero → padres después) 
-- Primero: tablas que referencian (tienen FK)
SET FOREIGN_KEY_CHECKS = 0;
DELETE FROM `fiscal_historicalretencionsufrida` WHERE 1=1 LIMIT 999999;
ALTER TABLE `fiscal_historicalretencionsufrida` AUTO_INCREMENT = 1;
DELETE FROM `fiscal_historicalcomprobantecompra` WHERE 1=1 LIMIT 999999;
ALTER TABLE `fiscal_historicalcomprobantecompra` AUTO_INCREMENT = 1;
DELETE FROM `fiscal_historicalcomprobanteventa` WHERE 1=1 LIMIT 999999;
ALTER TABLE `fiscal_historicalcomprobanteventa` AUTO_INCREMENT = 1;
DELETE FROM `fiscal_retencionsufrida` WHERE 1=1 LIMIT 999999;
ALTER TABLE `fiscal_retencionsufrida` AUTO_INCREMENT = 1;
-- Luego: tablas referenciadas
SET FOREIGN_KEY_CHECKS = 0;
DELETE FROM `fiscal_comprobantecompra` WHERE 1=1 LIMIT 999999;
ALTER TABLE `fiscal_comprobantecompra` AUTO_INCREMENT = 1;
DELETE FROM `fiscal_comprobanteventa` WHERE 1=1 LIMIT 999999;
ALTER TABLE `fiscal_comprobanteventa` AUTO_INCREMENT = 1;
DELETE FROM `fiscal_tokenwsaa` WHERE 1=1 LIMIT 999999;
ALTER TABLE `fiscal_tokenwsaa` AUTO_INCREMENT = 1;

-- ── Notificaciones (instancias, no la config) ──────────────
SET FOREIGN_KEY_CHECKS = 0;
DELETE FROM `notificaciones_notificacion` WHERE 1=1 LIMIT 999999;
ALTER TABLE `notificaciones_notificacion` AUTO_INCREMENT = 1;

-- ── Produccion (ORDEN CORRECTO: dependencias → maestros) ───
-- Primero: movimientos y transacciones
SET FOREIGN_KEY_CHECKS = 0;
DELETE FROM `produccion_pagotaller_unidades` WHERE 1=1 LIMIT 999999;
ALTER TABLE `produccion_pagotaller_unidades` AUTO_INCREMENT = 1;
DELETE FROM `produccion_pagotaller` WHERE 1=1 LIMIT 999999;
ALTER TABLE `produccion_pagotaller` AUTO_INCREMENT = 1;
DELETE FROM `produccion_depositomovimiento` WHERE 1=1 LIMIT 999999;
ALTER TABLE `produccion_depositomovimiento` AUTO_INCREMENT = 1;
DELETE FROM `produccion_movimientoinsumo` WHERE 1=1 LIMIT 999999;
ALTER TABLE `produccion_movimientoinsumo` AUTO_INCREMENT = 1;
-- Luego: maestros
SET FOREIGN_KEY_CHECKS = 0;
DELETE FROM `produccion_deposito` WHERE 1=1 LIMIT 999999;
ALTER TABLE `produccion_deposito` AUTO_INCREMENT = 1;
DELETE FROM `produccion_unidadfisica` WHERE 1=1 LIMIT 999999;
ALTER TABLE `produccion_unidadfisica` AUTO_INCREMENT = 1;
DELETE FROM `produccion_insumo` WHERE 1=1 LIMIT 999999;
ALTER TABLE `produccion_insumo` AUTO_INCREMENT = 1;
DELETE FROM `produccion_tipocambio` WHERE 1=1 LIMIT 999999;
ALTER TABLE `produccion_tipocambio` AUTO_INCREMENT = 1;
-- Historial produccion (solo tablas que existen)
DELETE FROM `produccion_historicaldeposito` WHERE 1=1 LIMIT 999999;
ALTER TABLE `produccion_historicaldeposito` AUTO_INCREMENT = 1;
DELETE FROM `produccion_historicalunidadfisica` WHERE 1=1 LIMIT 999999;
ALTER TABLE `produccion_historicalunidadfisica` AUTO_INCREMENT = 1;
DELETE FROM `produccion_historicalinsumo` WHERE 1=1 LIMIT 999999;
ALTER TABLE `produccion_historicalinsumo` AUTO_INCREMENT = 1;
DELETE FROM `produccion_historicaltipocambio` WHERE 1=1 LIMIT 999999;
ALTER TABLE `produccion_historicaltipocambio` AUTO_INCREMENT = 1;

-- ── Ventas (ORDEN CORRECTO: detalles → pedidos → clientes) 
-- Primero: detalles (referencian a pedidos)
SET FOREIGN_KEY_CHECKS = 0;
DELETE FROM `ventas_historicaldetallepedido` WHERE 1=1 LIMIT 999999;
ALTER TABLE `ventas_historicaldetallepedido` AUTO_INCREMENT = 1;
DELETE FROM `ventas_detallepedido` WHERE 1=1 LIMIT 999999;
ALTER TABLE `ventas_detallepedido` AUTO_INCREMENT = 1;
-- Luego: pedidos (referencian a clientes)
SET FOREIGN_KEY_CHECKS = 0;
DELETE FROM `ventas_historicalpedido` WHERE 1=1 LIMIT 999999;
ALTER TABLE `ventas_historicalpedido` AUTO_INCREMENT = 1;
DELETE FROM `ventas_pedido` WHERE 1=1 LIMIT 999999;
ALTER TABLE `ventas_pedido` AUTO_INCREMENT = 1;
-- Finalmente: clientes
SET FOREIGN_KEY_CHECKS = 0;
DELETE FROM `ventas_historicalcliente` WHERE 1=1 LIMIT 999999;
ALTER TABLE `ventas_historicalcliente` AUTO_INCREMENT = 1;
DELETE FROM `ventas_cliente` WHERE 1=1 LIMIT 999999;
ALTER TABLE `ventas_cliente` AUTO_INCREMENT = 1;

-- ── TABLAS CONSERVADAS (NO SE TOCAN) ───────────────────────
-- produccion_modelo                   ← modelos del producto
-- produccion_modeloinsumo             ← composición de materiales
-- produccion_historicalmodelo         ← historial de modelos
-- produccion_taller                   ← talleres
-- produccion_historicaltaller         ← historial de talleres
-- produccion_configuracionsistema     ← config singleton
-- produccion_configuraciongsheets     ← config singleton
--
-- auth_user                           ← usuarios
-- auth_group                          ← grupos
-- auth_user_groups                    ← relación usuario-grupo
-- auth_user_user_permissions          ← permisos directos
-- auth_group_permissions              ← permisos de grupos
-- usuarios_rol                        ← roles personalizados
-- usuarios_perfilusuario              ← perfiles de usuario
--
-- ventas_estadopedido                 ← referencia
-- ventas_metodopago                   ← referencia
-- ventas_canalventa                   ← referencia
-- ventas_esquemapreciocanal           ← referencia
-- ventas_historicalestadopedido       ← historial referencia
-- ventas_historicalcanalventa         ← historial referencia
-- ventas_historicalmetodopago         ← historial referencia
--
-- fiscal_alicuotaiva                  ← referencia (fixture)
-- fiscal_jurisdiccion                 ← referencia (fixture)
-- fiscal_configuracionfiscal          ← config singleton
-- fiscal_historicalconfiguracionfiscal
--
-- notificaciones_configuracionalerta  ← config singleton
--
-- django_migrations                   ← infraestructura Django
-- django_content_type                 ← infraestructura Django
-- auth_permission                     ← infraestructura Django

SET UNIQUE_CHECKS = 1;
SET FOREIGN_KEY_CHECKS = 1;

-- Script completado. Todos los datos operativos han sido purgados.
-- Modelos, talleres, usuarios, roles y configuraciones se conservaron.
