"""Catálogo de permisos granulares del sistema."""
from collections import OrderedDict

# ═══════════════════════════════════════════════════════════════
# Permisos disponibles, agrupados por sección.
# Cada permiso es una tupla (código, descripción_legible).
# El código sigue el formato: seccion.accion
# ═══════════════════════════════════════════════════════════════

PERMISOS_DISPONIBLES = OrderedDict([
    ('Ventas', [
        ('ventas.ver', 'Ver dashboard y pedidos'),
        ('ventas.crear', 'Crear pedidos y venta rápida'),
        ('ventas.editar', 'Editar pedidos'),
        ('ventas.eliminar', 'Eliminar pedidos'),
        ('ventas.exportar', 'Exportar pedidos'),
        ('ventas.ver_stock', 'Ver stock en depósitos / vidriera'),
    ]),
    ('Clientes', [
        ('clientes.ver', 'Ver clientes'),
        ('clientes.crear', 'Crear clientes'),
        ('clientes.editar', 'Editar clientes'),
        ('clientes.eliminar', 'Eliminar clientes'),
    ]),
    ('Canales y Estados', [
        ('canales.ver', 'Ver canales de venta'),
        ('canales.gestionar', 'Crear / editar / eliminar canales'),
        ('estados.ver', 'Ver estados de pedido'),
        ('estados.gestionar', 'Crear / editar estados'),
    ]),
    ('Envíos', [
        ('envios.ver', 'Ver panel de envíos'),
        ('envios.gestionar', 'Avanzar estado de envíos'),
        ('envios.costos', 'Configurar costos de envío'),
    ]),
    ('Producción — Modelos', [
        ('modelos.ver', 'Ver modelos'),
        ('modelos.crear', 'Crear modelos'),
        ('modelos.editar', 'Editar modelos'),
        ('modelos.eliminar', 'Eliminar modelos'),
    ]),
    ('Producción — Talleres', [
        ('talleres.ver', 'Ver talleres y detalle'),
        ('talleres.crear', 'Crear talleres'),
        ('talleres.editar', 'Editar talleres'),
        ('talleres.eliminar', 'Eliminar talleres'),
        ('talleres.pagos', 'Registrar pagos a talleres'),
    ]),
    ('Producción — Insumos', [
        ('insumos.ver', 'Ver insumos'),
        ('insumos.crear', 'Crear insumos'),
        ('insumos.editar', 'Editar insumos'),
        ('insumos.eliminar', 'Eliminar insumos'),
    ]),
    ('Producción — Unidades', [
        ('unidades.ver', 'Ver unidades físicas'),
        ('unidades.crear', 'Crear unidades'),
        ('unidades.editar', 'Editar unidades'),
        ('unidades.eliminar', 'Eliminar unidades'),
    ]),
    ('Producción — Depósitos', [
        ('produccion.cambiar_deposito', 'Crear/editar/eliminar depósitos y transferir unidades'),
    ]),
    ('Producción — Pipeline', [
        ('pipeline.ver', 'Ver pipeline de producción'),
        ('pipeline.avanzar', 'Avanzar estado de unidades'),
        ('pipeline.enviar_corte', 'Enviar a corte'),
        ('pipeline.enviar_confeccion', 'Enviar a confección'),
    ]),
    ('Producción — Ajustes', [
        ('ajustes.ver', 'Ver ajustes y tipo de cambio'),
        ('ajustes.editar', 'Editar ajustes y tipo de cambio'),
    ]),
    ('Fiscal', [
        ('fiscal.ver', 'Ver dashboard y comprobantes de venta'),
        ('fiscal.configurar', 'Configurar datos fiscales y ARCA'),
        ('fiscal.facturar', 'Emitir comprobantes'),
        ('fiscal.compras', 'Gestionar comprobantes de compra'),
        ('fiscal.retenciones', 'Gestionar retenciones'),
        ('fiscal.libros', 'Ver libro IVA / SIFERE'),
        ('fiscal.importar', 'Importar y conciliar retenciones'),
    ]),
    ('Reportes', [
        ('reportes.ver', 'Ver reportes'),
        ('reportes.exportar', 'Exportar reportes'),
    ]),
    ('Auditoría', [
        ('auditoria.ver', 'Ver registros de auditoría'),
        ('auditoria.exportar', 'Exportar auditoría'),
    ]),
    ('Notificaciones', [
        ('notificaciones.configurar', 'Configurar umbrales de alertas'),
        ('notificaciones.generar', 'Generar alertas manualmente'),
    ]),
    ('Usuarios', [
        ('usuarios.ver', 'Ver lista de usuarios'),
        ('usuarios.crear', 'Crear usuarios'),
        ('usuarios.editar', 'Editar usuarios y roles'),
    ]),
])

# Lista plana de todos los códigos de permiso
TODOS_LOS_PERMISOS = [code for perms in PERMISOS_DISPONIBLES.values() for code, _ in perms]

# ═══════════════════════════════════════════════════════════════
# Roles predeterminados que se crean en la primera migración
# ═══════════════════════════════════════════════════════════════

ROLES_PREDETERMINADOS = {
    'Admin': {
        'color': '#7c3aed',
        'icono': 'fa-shield-halved',
        'descripcion': 'Acceso completo a todas las secciones del sistema.',
        'permisos': ['__all__'],
    },
    'Operario': {
        'color': '#d97706',
        'icono': 'fa-hard-hat',
        'descripcion': 'Gestión de producción: talleres, modelos, insumos, unidades y pipeline.',
        'permisos': [
            'modelos.ver', 'modelos.crear', 'modelos.editar', 'modelos.eliminar',
            'talleres.ver', 'talleres.crear', 'talleres.editar', 'talleres.eliminar', 'talleres.pagos',
            'insumos.ver', 'insumos.crear', 'insumos.editar', 'insumos.eliminar',
            'unidades.ver', 'unidades.crear', 'unidades.editar', 'unidades.eliminar',
            'pipeline.ver', 'pipeline.avanzar', 'pipeline.enviar_corte', 'pipeline.enviar_confeccion',
            'ajustes.ver', 'ajustes.editar',
            'ventas.ver_stock',
            'produccion.cambiar_deposito',
        ],
    },
    'Vendedor': {
        'color': '#059669',
        'icono': 'fa-cash-register',
        'descripcion': 'Gestión de ventas, clientes, envíos y facturación.',
        'permisos': [
            'ventas.ver', 'ventas.crear', 'ventas.editar', 'ventas.eliminar', 'ventas.exportar',
            'clientes.ver', 'clientes.crear', 'clientes.editar', 'clientes.eliminar',
            'canales.ver', 'canales.gestionar',
            'estados.ver',
            'envios.ver', 'envios.gestionar',
            'unidades.ver',
            'ventas.ver_stock',
            'fiscal.ver', 'fiscal.facturar',
            'reportes.ver', 'reportes.exportar',
        ],
    },
}
