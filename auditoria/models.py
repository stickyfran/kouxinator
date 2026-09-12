from django.db import models
from django.conf import settings
from django.apps import apps
from decimal import Decimal
from collections import defaultdict


class RegistroAuditoria(models.Model):
    """Registra cada creación, edición o eliminación en el sistema."""

    ACCIONES = [
        ('CREAR', 'Crear'),
        ('EDITAR', 'Editar'),
        ('ELIMINAR', 'Eliminar'),
    ]

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='auditorias',
    )
    accion = models.CharField(max_length=10, choices=ACCIONES)
    modelo = models.CharField(max_length=80, help_text='Nombre del modelo afectado')
    objeto_id = models.PositiveIntegerField(null=True, blank=True)
    objeto_repr = models.CharField(max_length=255, help_text='Representación textual del objeto')
    cambios = models.JSONField(
        default=dict, blank=True,
        help_text='Diff de cambios en formato {campo: {old, new}}',
    )
    ip = models.GenericIPAddressField(null=True, blank=True)
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'Registro de auditoría'
        verbose_name_plural = 'Registros de auditoría'

    def __str__(self):
        return f'{self.get_accion_display()} {self.modelo} — {self.objeto_repr}'

    # ─── Mapa de FK fields → Modelos ────────────────────────────────
    # Clave: nombre del campo en el snapshot (model_to_dict).
    # Valor: (app_label, model_name) para resolver el FK a un label.
    _FK_LOOKUPS = {
        'estado_logistico': ('ventas', 'EstadoPedido'),
        'canal': ('ventas', 'CanalVenta'),
        'cliente': ('ventas', 'Cliente'),
        'metodo_pago': ('ventas', 'MetodoPago'),
        'pedido': ('ventas', 'Pedido'),
        'unidad_fisica': ('produccion', 'UnidadFisica'),
        'modelo': ('produccion', 'Modelo'),
        'taller_corte': ('produccion', 'Taller'),
        'taller_confeccion': ('produccion', 'Taller'),
        'deposito': ('produccion', 'Deposito'),
        'proveedor': ('produccion', 'Proveedor'),
        'insumo': ('produccion', 'Insumo'),
        'usuario': ('auth', 'User'),
        'registrado_por': ('auth', 'User'),
    }

    _FK_MODEL_CACHE = {}

    @classmethod
    def _get_fk_model(cls, campo):
        """Retorna la clase Django para un campo FK conocido, o None."""
        if campo in cls._FK_MODEL_CACHE:
            return cls._FK_MODEL_CACHE[campo]
        lookup = cls._FK_LOOKUPS.get(campo)
        if lookup is None:
            cls._FK_MODEL_CACHE[campo] = None
            return None
        try:
            model_class = apps.get_model(lookup[0], lookup[1])
            cls._FK_MODEL_CACHE[campo] = model_class
            return model_class
        except LookupError:
            cls._FK_MODEL_CACHE[campo] = None
            return None

    # ─── Model Label → Django Model Class Resolution ──────────────

    _MODEL_LABEL_MAP = None

    @classmethod
    def _build_model_label_map(cls):
        m = {}
        for model in apps.get_models():
            key = model._meta.verbose_name.title()
            if key not in m:
                m[key] = model
        cls._MODEL_LABEL_MAP = m
        return m

    @classmethod
    def resolve_model_class(cls, modelo_label):
        if cls._MODEL_LABEL_MAP is None:
            cls._build_model_label_map()
        return cls._MODEL_LABEL_MAP.get(modelo_label)

    # ─── Contexto Rico ─────────────────────────────────────────────

    @property
    def contexto(self):
        ModelClass = self.resolve_model_class(self.modelo)
        if ModelClass is None:
            return self._contexto_generico()

        obj = None
        obj_existe = False
        if self.objeto_id:
            obj = self._try_get_obj(ModelClass, self.objeto_id)
            if obj is not None:
                obj_existe = True

        return self._resolver_contexto(ModelClass, obj, obj_existe)

    def _try_get_obj(self, model_class, pk):
        if hasattr(model_class, 'all_objects'):
            try:
                return model_class.all_objects.select_related().filter(pk=pk).first()
            except Exception:
                pass
        try:
            return model_class.objects.select_related().filter(pk=pk).first()
        except Exception:
            return None

    def _contexto_generico(self):
        cards = []
        if self.objeto_id:
            cards.append({
                'label': 'ID del objeto',
                'valor': str(self.objeto_id),
                'icono': 'fa-hashtag',
            })
        return {
            'resuelto': False,
            'tipo': 'generico',
            'obj': None,
            'obj_existe': False,
            'resumen': f'{self.get_accion_display()} — {self.modelo}: {self.objeto_repr}',
            'links': [{
                'label': f'Filtrar por {self.modelo}',
                'url': f'/auditoria/?modelo={self.modelo}',
                'icono': 'fa-filter',
            }],
            'info_cards': cards,
        }

    def _resolver_contexto(self, ModelClass, obj, obj_existe):
        tipo = ModelClass._meta.model_name

        if tipo == 'detallepedido':
            return self._ctx_detalle_pedido(obj, obj_existe)
        elif tipo == 'pedido':
            return self._ctx_pedido(obj, obj_existe)
        elif tipo == 'unidadfisica':
            return self._ctx_unidad_fisica(obj, obj_existe)
        elif tipo == 'cliente':
            return self._ctx_cliente(obj, obj_existe)
        elif tipo == 'pagopedido':
            return self._ctx_pago_pedido(obj, obj_existe)
        else:
            return self._ctx_generico_con_clase(ModelClass, obj, obj_existe)

    # ─── Resolvers por tipo ────────────────────────────────────────

    def _ctx_detalle_pedido(self, obj, obj_existe):
        from ventas.models import DetallePedido, Pedido

        pedido = None
        cliente = None
        modelo_str = None
        modelo_color = None
        modelo_talle = None
        precio = None
        pedido_id_val = None

        if isinstance(obj, DetallePedido):
            pedido = obj.pedido
            cliente = pedido.cliente if pedido else None
            modelo_str, modelo_color, modelo_talle = self._modelo_desde_detalle(obj)
            precio = obj.precio_final_cobrado
            pedido_id_val = pedido.pk if pedido else None

        if pedido_id_val is None and 'pedido' in self.cambios:
            pedido_id_val = self._resolve_fk_value_from_cambios('pedido')
            if pedido_id_val and pedido is None:
                pedido = self._try_get_obj(Pedido, pedido_id_val)

        if pedido and cliente is None:
            cliente = pedido.cliente if hasattr(pedido, 'cliente') else None

        if modelo_str is None:
            desc = self.cambios.get('descripcion', {})
            modelo_str = desc.get('new') or desc.get('old', '—')

        if precio is None:
            pr = self.cambios.get('precio_final_cobrado', {})
            try:
                precio = Decimal(str(pr.get('new') or pr.get('old', 0)))
            except Exception:
                precio = None

        cards = []
        links = []

        if pedido:
            canal_nombre = str(pedido.canal) if hasattr(pedido, 'canal') and pedido.canal else ''
            total = getattr(pedido, 'monto_total', None)
            subtitulo_pedido = canal_nombre
            if total:
                subtitulo_pedido += f' — ${total:,.2f}'
            cards.append({
                'label': 'Pedido',
                'valor': f'#{pedido.pk}',
                'subtitulo': subtitulo_pedido,
                'url': f'/ventas/pedidos/{pedido.pk}/',
                'icono': 'fa-receipt',
            })
            links.append({
                'label': f'Ver Pedido #{pedido.pk}',
                'url': f'/ventas/pedidos/{pedido.pk}/',
                'icono': 'fa-receipt',
            })

        if cliente:
            cards.append({
                'label': 'Cliente',
                'valor': cliente.nombre,
                'url': f'/ventas/clientes/{cliente.pk}/',
                'icono': 'fa-user',
            })
            links.append({
                'label': f'Ver Cliente: {cliente.nombre}',
                'url': f'/ventas/clientes/{cliente.pk}/',
                'icono': 'fa-user',
            })

        modelo_display = modelo_str or '—'
        if modelo_talle and modelo_talle != '—':
            modelo_display += f' · Talle {modelo_talle}'
        if modelo_color:
            modelo_display += f' · {modelo_color}'

        cards.append({
            'label': 'Modelo / Ítem',
            'valor': modelo_display,
            'icono': 'fa-tshirt',
        })

        if precio:
            cards.append({
                'label': 'Precio',
                'valor': f'${precio:,.2f}',
                'icono': 'fa-dollar-sign',
            })

        resumen = self._build_resumen_detalle(pedido, cliente, modelo_str, modelo_talle, modelo_color, precio)

        return {
            'resuelto': True,
            'tipo': 'detalle_pedido',
            'obj': obj,
            'obj_existe': obj_existe,
            'resumen': resumen,
            'links': links,
            'info_cards': cards,
        }

    def _ctx_pedido(self, obj, obj_existe):
        from ventas.models import Pedido

        pedido = obj if isinstance(obj, Pedido) else None

        cards = []
        links = []
        items = []

        if pedido:
            if pedido.cliente:
                cards.append({
                    'label': 'Cliente',
                    'valor': pedido.cliente.nombre,
                    'url': f'/ventas/clientes/{pedido.cliente.pk}/',
                    'icono': 'fa-user',
                })
                links.append({
                    'label': f'Ver Cliente: {pedido.cliente.nombre}',
                    'url': f'/ventas/clientes/{pedido.cliente.pk}/',
                    'icono': 'fa-user',
                })

            canal_str = str(pedido.canal) if pedido.canal else '—'
            cards.append({
                'label': 'Canal',
                'valor': canal_str,
                'icono': 'fa-store',
            })

            estado = str(pedido.estado_logistico) if pedido.estado_logistico else '—'
            cards.append({
                'label': 'Estado',
                'valor': estado,
                'icono': 'fa-tag',
            })

            cards.append({
                'label': 'Total',
                'valor': f'${pedido.monto_total:,.2f}',
                'icono': 'fa-dollar-sign',
            })

            if pedido.nombre_comprador:
                cards.append({
                    'label': 'Comprador',
                    'valor': pedido.nombre_comprador,
                    'icono': 'fa-user-pen',
                })

            cards.append({
                'label': 'Pedido',
                'valor': f'#{pedido.pk}',
                'url': f'/ventas/pedidos/{pedido.pk}/',
                'icono': 'fa-receipt',
            })
            links.append({
                'label': f'Ver Pedido #{pedido.pk}',
                'url': f'/ventas/pedidos/{pedido.pk}/',
                'icono': 'fa-receipt',
            })

            # Si el pedido está soft-deleteado y la acción fue eliminar,
            # ofrecer enlace para restaurar (lleva a confirmación vía GET)
            if pedido.is_deleted and self.accion == 'ELIMINAR':
                links.append({
                    'label': f'Restaurar Pedido #{pedido.pk}',
                    'url': f'/ventas/pedidos/{pedido.pk}/restaurar/',
                    'icono': 'fa-rotate-left',
                })

            items = self._get_pedido_items(pedido.pk)

            cliente_str = pedido.cliente.nombre if pedido.cliente else pedido.nombre_comprador or '—'
            item_count = f' ({len(items)} ítem{"s" if len(items) != 1 else ""})' if items else ''
            resumen = f'{self.get_accion_display()} — Pedido #{pedido.pk} — {cliente_str} — ${pedido.monto_total:,.2f}{item_count}'
        else:
            obj_id_str = str(self.objeto_id or '?')
            resumen = f'{self.get_accion_display()} — Pedido #{obj_id_str} — {self.objeto_repr}'
            cards.append({
                'label': 'Pedido',
                'valor': f'#{obj_id_str}',
                'icono': 'fa-receipt',
            })
            items = self._get_pedido_items(self.objeto_id)

        return {
            'resuelto': True,
            'tipo': 'pedido',
            'obj': obj,
            'obj_existe': obj_existe,
            'resumen': resumen,
            'links': links,
            'info_cards': cards,
            'items': items,
        }

    def _get_pedido_items(self, pedido_pk):
        from ventas.models import DetallePedido
        if not pedido_pk:
            return []
        try:
            qs = (DetallePedido.all_objects
                  .filter(pedido_id=pedido_pk)
                  .select_related('unidad_fisica__modelo')
                  .order_by('pk'))
            items = []
            for d in qs:
                modelo_nombre = '—'
                modelo_color = None
                modelo_talle = None
                if d.unidad_fisica and d.unidad_fisica.modelo:
                    m = d.unidad_fisica.modelo
                    modelo_nombre = m.nombre if hasattr(m, 'nombre') else str(m)
                    modelo_color = getattr(m, 'color', '') or None
                    modelo_talle = getattr(m, 'talle', '') or None
                elif d.descripcion:
                    modelo_nombre = d.descripcion

                items.append({
                    'pk': d.pk,
                    'modelo_nombre': modelo_nombre,
                    'modelo_color': modelo_color,
                    'modelo_talle': modelo_talle,
                    'precio': d.precio_final_cobrado,
                    'unidad_fisica_id': d.unidad_fisica_id,
                    'is_deleted': d.is_deleted,
                })
            return items
        except Exception:
            return []

    def _ctx_unidad_fisica(self, obj, obj_existe):
        from produccion.models import UnidadFisica

        unidad = obj if isinstance(obj, UnidadFisica) else None

        cards = []
        links = []

        if unidad:
            if unidad.modelo:
                m = unidad.modelo
                nombre = m.nombre if hasattr(m, 'nombre') else str(m)
                color = getattr(m, 'color', '') or ''
                talle = getattr(m, 'talle', '') or ''
                genero = getattr(m, 'genero', '') or ''
                label_modelo = nombre
                if color:
                    label_modelo += f' · {color}'
                if talle:
                    label_modelo += f' · Talle {talle}'

                cards.append({
                    'label': 'Modelo',
                    'valor': label_modelo,
                    'url': f'/produccion/modelos/{m.pk}/',
                    'icono': 'fa-tshirt',
                })
                links.append({
                    'label': 'Ver Modelo',
                    'url': f'/produccion/modelos/{m.pk}/',
                    'icono': 'fa-tshirt',
                })

            if unidad.pedido:
                cards.append({
                    'label': 'Pedido',
                    'valor': f'#{unidad.pedido.pk}',
                    'url': f'/ventas/pedidos/{unidad.pedido.pk}/',
                    'icono': 'fa-receipt',
                })
                links.append({
                    'label': f'Ver Pedido #{unidad.pedido.pk}',
                    'url': f'/ventas/pedidos/{unidad.pedido.pk}/',
                    'icono': 'fa-receipt',
                })

            estado_display = (unidad.get_estado_produccion_display()
                              if hasattr(unidad, 'get_estado_produccion_display')
                              else unidad.estado_produccion)
            cards.append({
                'label': 'Estado',
                'valor': estado_display,
                'icono': 'fa-gear',
            })

            if unidad.costo_corte_real or unidad.costo_confeccion_real:
                total_cost = unidad.costo_corte_real + unidad.costo_confeccion_real
                cards.append({
                    'label': 'Costo total',
                    'valor': f'${total_cost:,.2f}',
                    'icono': 'fa-chart-line',
                })

            resumen = f'{self.get_accion_display()} — Unidad #{unidad.pk} — {unidad}'
        else:
            resumen = f'{self.get_accion_display()} — Unidad Física (#{self.objeto_id}) — {self.objeto_repr}'

        return {
            'resuelto': True,
            'tipo': 'unidad_fisica',
            'obj': obj,
            'obj_existe': obj_existe,
            'resumen': resumen,
            'links': links,
            'info_cards': cards,
        }

    def _ctx_cliente(self, obj, obj_existe):
        from ventas.models import Cliente

        cliente = obj if isinstance(obj, Cliente) else None

        cards = []
        links = []

        if cliente:
            cards.append({
                'label': 'Cliente',
                'valor': cliente.nombre,
                'url': f'/ventas/clientes/{cliente.pk}/',
                'icono': 'fa-user',
            })
            links.append({
                'label': f'Ver Cliente: {cliente.nombre}',
                'url': f'/ventas/clientes/{cliente.pk}/',
                'icono': 'fa-user',
            })

            if cliente.email:
                cards.append({'label': 'Email', 'valor': cliente.email, 'icono': 'fa-envelope'})
            if cliente.telefono:
                cards.append({'label': 'Teléfono', 'valor': cliente.telefono, 'icono': 'fa-phone'})
            if cliente.direccion:
                cards.append({'label': 'Dirección', 'valor': cliente.direccion[:60], 'icono': 'fa-location-dot'})
            if getattr(cliente, 'es_mayorista', False):
                cards.append({'label': 'Tipo', 'valor': 'Mayorista', 'icono': 'fa-bag-shopping'})

            try:
                pedidos_count = cliente.pedido_set.count()
                if pedidos_count:
                    cards.append({
                        'label': 'Pedidos',
                        'valor': str(pedidos_count),
                        'icono': 'fa-receipt',
                    })
            except Exception:
                pass

            resumen = f'{self.get_accion_display()} — Cliente: {cliente.nombre}'
            if cliente.email:
                resumen += f' ({cliente.email})'
        else:
            resumen = f'{self.get_accion_display()} — Cliente (#{self.objeto_id}) — {self.objeto_repr}'

        return {
            'resuelto': True,
            'tipo': 'cliente',
            'obj': obj,
            'obj_existe': obj_existe,
            'resumen': resumen,
            'links': links,
            'info_cards': cards,
        }

    def _ctx_pago_pedido(self, obj, obj_existe):
        from ventas.models import PagoPedido, Pedido

        pago = obj if isinstance(obj, PagoPedido) else None

        cards = []
        links = []

        if pago:
            cards.append({
                'label': 'Monto',
                'valor': f'${pago.monto:,.2f}',
                'icono': 'fa-dollar-sign',
            })
            if pago.metodo_pago:
                cards.append({
                    'label': 'Método de pago',
                    'valor': str(pago.metodo_pago),
                    'icono': 'fa-credit-card',
                })
            cards.append({
                'label': 'Pedido',
                'valor': f'#{pago.pedido_id}',
                'url': f'/ventas/pedidos/{pago.pedido_id}/',
                'icono': 'fa-receipt',
            })
            links.append({
                'label': f'Ver Pedido #{pago.pedido_id}',
                'url': f'/ventas/pedidos/{pago.pedido_id}/',
                'icono': 'fa-receipt',
            })

            if pago.notas:
                cards.append({
                    'label': 'Notas',
                    'valor': pago.notas[:60],
                    'icono': 'fa-note-sticky',
                })

            resumen = f'{self.get_accion_display()} — Pago ${pago.monto:,.2f} — Pedido #{pago.pedido_id}'
        else:
            resumen = f'{self.get_accion_display()} — Pago — {self.objeto_repr}'

        return {
            'resuelto': True,
            'tipo': 'pago_pedido',
            'obj': obj,
            'obj_existe': obj_existe,
            'resumen': resumen,
            'links': links,
            'info_cards': cards,
        }

    def _ctx_generico_con_clase(self, ModelClass, obj, obj_existe):
        cards = []
        links = []
        if obj:
            try:
                cards.append({
                    'label': 'Objeto',
                    'valor': str(obj)[:80],
                    'icono': 'fa-cube',
                })
            except Exception:
                pass

        return {
            'resuelto': True,
            'tipo': ModelClass._meta.model_name,
            'obj': obj,
            'obj_existe': obj_existe,
            'resumen': f'{self.get_accion_display()} — {self.modelo}: {self.objeto_repr}',
            'links': links,
            'info_cards': cards,
        }

    # ─── Helpers ───────────────────────────────────────────────────

    def _modelo_desde_detalle(self, detalle):
        nombre = '—'
        color = None
        talle = None
        if detalle.unidad_fisica and detalle.unidad_fisica.modelo:
            m = detalle.unidad_fisica.modelo
            nombre = m.nombre if hasattr(m, 'nombre') else str(m)
            color = getattr(m, 'color', '') or None
            talle = getattr(m, 'talle', '') or None
        elif detalle.descripcion:
            nombre = detalle.descripcion
        return nombre, color, talle

    def _extract_pedido_id(self, pedido_str):
        import re
        match = re.search(r'#(\d+)', str(pedido_str))
        if match:
            try:
                return int(match.group(1))
            except ValueError:
                pass
        return None

    def _resolve_fk_value_from_cambios(self, campo):
        """Extrae el valor (entero) de un campo FK desde self.cambios."""
        vals = (self.cambios or {}).get(campo)
        if isinstance(vals, dict):
            return vals.get('new') or vals.get('old')
        return vals

    def _build_resumen_detalle(self, pedido, cliente, modelo, talle, color, precio):
        parts = [f'{self.get_accion_display()}']
        if pedido:
            parts.append(f'Pedido #{pedido.pk}')
        else:
            parts.append('(pedido desconocido)')

        if modelo and modelo != '—':
            item_str = modelo
            if talle and talle != '—':
                item_str += f' Talle {talle}'
            if color:
                item_str += f' {color}'
            parts.append(f'— {item_str}')

        if precio:
            parts.append(f'— ${precio:,.2f}')

        if cliente:
            parts.append(f'— {cliente.nombre}')
        elif pedido and getattr(pedido, 'nombre_comprador', ''):
            parts.append(f'— {pedido.nombre_comprador}')

        return ' '.join(parts)

    # ─── Parent Key ───────────────────────────────────

    @property
    def parent_key(self):
        ModelClass = self.resolve_model_class(self.modelo)
        if ModelClass is None:
            return None

        tipo = ModelClass._meta.model_name

        if tipo == 'detallepedido':
            pedido_id = None
            cambios = self.cambios or {}

            if 'pedido' in cambios:
                pedido_id = self._resolve_fk_value_from_cambios('pedido')
            if pedido_id is None and 'pedido_id' in cambios:
                pedido_id = (cambios['pedido_id'].get('new')
                             or cambios['pedido_id'].get('old'))

            if pedido_id is not None:
                try:
                    return ('Pedido', int(pedido_id))
                except (ValueError, TypeError):
                    pass
            return None

        if tipo in ('pedido', 'unidadfisica', 'pagopedido'):
            if self.objeto_id:
                return (self.modelo, self.objeto_id)
            return None

        if self.objeto_id:
            return (self.modelo, self.objeto_id)
        return None

    # ─── Registros relacionados ────────────────────────────────────

    def registros_relacionados(self, limite=30):
        parent = self.parent_key
        if parent is None:
            return RegistroAuditoria.objects.none()

        parent_modelo, parent_id = parent

        q_direct = models.Q(modelo=parent_modelo, objeto_id=parent_id)

        if parent_modelo == 'Pedido':
            q_children = models.Q(
                modelo__in=['Detalle De Pedido', 'Pago De Pedido', 'Imagen De Pedido',
                            'Pedido Externo Vinculo', 'Movimiento Envio'],
                cambios__pedido__contains=parent_id,
            ) | models.Q(
                modelo__in=['Detalle De Pedido', 'Pago De Pedido'],
                cambios__pedido__contains=f'#{parent_id}',
            )
            q = q_direct | q_children
        else:
            q = q_direct

        return (RegistroAuditoria.objects
                .filter(q)
                .exclude(pk=self.pk)
                .select_related('usuario')
                .order_by('-fecha')[:limite])

    # ─── Cambios Lista (FK resolution vía DB) ──────────────────────

    @property
    def cambios_lista(self):
        """
        Devuelve los cambios como lista de dicts para iterar en template.
        - Agrupa campos en categorías lógicas
        - Resuelve FK IDs contra la DB: '3' → '3 (Web)'
        """
        if not self.cambios:
            return []

        cambios = self.cambios

        # 1. Pre-construir cache de FK labels consultando la DB una sola vez por modelo
        fk_cache = self._build_fk_label_cache(cambios)

        raw_items = []
        for campo, vals in cambios.items():
            if isinstance(vals, dict):
                anterior = vals.get('old', '—')
                nuevo = vals.get('new', '—')
                anterior, nuevo = self._resolver_fk(campo, anterior, nuevo, fk_cache)
                raw_items.append({
                    'campo': campo,
                    'campo_legible': self._campo_legible(campo),
                    'anterior': anterior,
                    'nuevo': nuevo,
                    'grupo': self._grupo_campo(campo),
                })
            else:
                raw_items.append({
                    'campo': campo,
                    'campo_legible': self._campo_legible(campo),
                    'anterior': '—',
                    'nuevo': str(vals),
                    'grupo': self._grupo_campo(campo),
                })

        grupo_orden = {
            'identidad': 0,
            'relaciones': 1,
            'montos': 2,
            'estado': 3,
            'metadata': 4,
            'otros': 5,
        }
        raw_items.sort(key=lambda x: (grupo_orden.get(x['grupo'], 5), x['campo']))

        return raw_items

    def _build_fk_label_cache(self, cambios):
        """
        Escanea los cambios en busca de campos FK conocidos, recolecta los IDs
        y hace consultas batch a la DB para obtener sus representaciones str().
        Retorna dict: {fk_field: {pk: label}}
        """
        # Agrupar IDs por modelo
        ids_por_modelo = defaultdict(set)
        for campo in cambios:
            model_class = self._get_fk_model(campo)
            if model_class is None:
                continue
            vals = cambios[campo]
            if not isinstance(vals, dict):
                continue
            for key in ('old', 'new'):
                val = vals.get(key)
                if val is not None and val != '—' and val != '':
                    try:
                        ids_por_modelo[campo].add(int(val))
                    except (ValueError, TypeError):
                        pass

        if not ids_por_modelo:
            return {}

        # Consultar batch por modelo
        cache = {}
        for campo, ids in ids_por_modelo.items():
            model_class = self._get_fk_model(campo)
            if model_class is None:
                continue
            try:
                qs = model_class.objects.filter(pk__in=list(ids))
                cache[campo] = {obj.pk: str(obj) for obj in qs}
                # Also try all_objects for soft-delete models
                if hasattr(model_class, 'all_objects') and len(cache[campo]) < len(ids):
                    extra = model_class.all_objects.filter(pk__in=list(ids)).exclude(
                        pk__in=list(cache[campo].keys())
                    )
                    for obj in extra:
                        cache[campo][obj.pk] = str(obj)
            except Exception:
                cache[campo] = {}

        return cache

    def _resolver_fk(self, campo, anterior, nuevo, fk_cache):
        """
        Si campo es una FK conocida, reemplaza el ID raw con 'ID (Label)'.
        """
        if campo not in self._FK_LOOKUPS:
            return anterior, nuevo

        campo_cache = fk_cache.get(campo, {})

        def fmt(val):
            if val is None or val == '—' or val == '':
                return val
            try:
                pk = int(val)
                label = campo_cache.get(pk)
                if label:
                    return f'{pk} ({label})'
            except (ValueError, TypeError):
                pass
            return str(val)

        return fmt(anterior), fmt(nuevo)

    def _campo_legible(self, campo):
        overrides = {
            'precio_final_cobrado': 'Precio',
            'unidad_fisica': 'Unidad Física',
            'estado_previo': 'Estado previo',
            'metodo_pago': 'Método de pago',
            'moneda_pago': 'Moneda',
            'nombre_comprador': 'Comprador',
            'direccion_envio': 'Dirección de envío',
            'telefono_envio': 'Teléfono',
            'localidad_envio': 'Localidad',
            'estado_envio': 'Estado de envío',
            'requiere_envio': 'Requiere envío',
            'fecha_creacion': 'Fecha de creación',
            'monto_total': 'Monto total',
            'monto_sena': 'Seña',
            'es_personalizada': 'Personalizada',
            'notas_medidas': 'Medidas / Notas',
            'estado_produccion': 'Estado producción',
            'pedido': 'Pedido',
            'estado_logistico': 'Estado logístico',
            'cliente': 'Cliente',
            'canal': 'Canal',
            'metodo_pago': 'Método de pago',
            'unidad_fisica': 'Unidad Física',
            'modelo': 'Modelo',
            'taller_corte': 'Taller corte',
            'taller_confeccion': 'Taller confección',
            'deposito': 'Depósito',
            'proveedor': 'Proveedor',
            'insumo': 'Insumo',
            'usuario': 'Usuario',
            'registrado_por': 'Registrado por',
        }
        if campo in overrides:
            return overrides[campo]
        return campo.replace('_', ' ').title()

    def _grupo_campo(self, campo):
        if campo in ('descripcion', 'nombre', 'objeto_repr', 'notas', 'notas_medidas',
                     'talle', 'color', 'genero', 'notas_produccion'):
            return 'identidad'
        if campo in self._FK_LOOKUPS or campo.endswith('_id'):
            return 'relaciones'
        if campo in ('precio_final_cobrado', 'monto_total', 'monto_sena', 'precio',
                     'costo_corte_real', 'costo_confeccion_real', 'costo_insumos_manual',
                     'costo_corte_manual', 'costo_confeccion_manual', 'monto', 'precio_lista',
                     'costo_unitario', 'costo_corte', 'costo_confeccion'):
            return 'montos'
        if campo in ('estado_previo', 'estado_produccion', 'estado_envio',
                     'requiere_envio', 'is_deleted', 'activo', 'pagado_corte',
                     'pagado_confeccion', 'es_personalizada', 'resolved', 'es_arreglo'):
            return 'estado'
        if campo in ('fecha_creacion', 'fecha', 'fecha_stock', 'fecha_vendido',
                     'fecha_corte', 'fecha_confeccion', 'fecha_pago_corte',
                     'fecha_pago_confeccion', 'ip', 'moneda_pago', 'moneda',
                     'fecha_actualizacion'):
            return 'metadata'
        return 'otros'

    # ─── Propiedades existentes ────────────────────────────────────

    @property
    def icono_accion(self):
        return {
            'CREAR': 'fa-plus-circle text-emerald-500',
            'EDITAR': 'fa-pen-to-square text-amber-500',
            'ELIMINAR': 'fa-trash text-red-500',
        }.get(self.accion, 'fa-circle text-slate-400')

    @property
    def badge_accion(self):
        return {
            'CREAR': 'bg-emerald-100 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-400',
            'EDITAR': 'bg-amber-100 dark:bg-amber-950/40 text-amber-700 dark:text-amber-400',
            'ELIMINAR': 'bg-red-100 dark:bg-red-950/40 text-red-700 dark:text-red-400',
        }.get(self.accion, 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300')
