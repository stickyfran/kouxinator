
        fetch(AJAX_URL, { method: 'POST', body: formData })
            .then(function(r) { return r.json(); })
            .then(function(res) {
                if (res.success && res.data && res.data.html) {
                    content.innerHTML = res.data.html;
                    var scripts = content.querySelectorAll('script');
                    scripts.forEach(function(s) {
                        var newScript = document.createElement('script');
                        newScript.textContent = s.textContent;
                        document.body.appendChild(newScript);
                    });
                }
            })
            .catch(function(e) {
                console.error('Error al actualizar checkout:', e);
            });
    };

    window.closeCheckoutView = function(skipHistory) {
        var drawer  = document.getElementById('cb-checkout-view');
        var overlay = document.getElementById('cb-checkout-overlay');

        if (drawer) drawer.classList.remove('open');
        if (overlay) overlay.classList.remove('open');

        resetHeaderBreadcrumbPill();

        if (!skipHistory && window.history && window.history.pushState) {
            window.history.pushState(null, '', HOME_URL);
        }
    };

    // ─── Single Product SPA View JS Logic ────────────────────────────────────
    var currentActiveVariationId = null;
    var savedCatalogScrollTop = 0;
    var savedRowIndex = 0;
    var crumbTimer = null;

    function updateHeaderBreadcrumbPill(pName, startTimer) {
        clearTimeout(crumbTimer);
        var activePill = document.querySelector('.cb-cat-pill.active');
        if (!activePill) return;

        var existingCrumb = activePill.querySelector('.cb-pill-crumb');
        if (!existingCrumb) {
            existingCrumb = document.createElement('span');
            existingCrumb.className = 'cb-pill-crumb';
            activePill.appendChild(existingCrumb);
        }

        activePill.classList.add('has-product-crumb');
        var txt = pName ? pName : 'Cargando...';
        existingCrumb.innerHTML = '<span class="cb-pill-crumb-sep">›</span><span class="cb-pill-crumb-text">' + txt + '</span><span class="cb-pill-crumb-dot" title="' + txt + '"></span>';
        existingCrumb.classList.remove('folded');

        if (startTimer) {
            crumbTimer = setTimeout(function() {
                foldHeaderBreadcrumbPill();
            }, 2500);
        }
    }

    function foldHeaderBreadcrumbPill() {
        var isDesktop = window.innerWidth > 640;
        if (isDesktop && !shouldCollapseDesktop) return; // No contraer en Desktop si no está activado

        var activePill = document.querySelector('.cb-cat-pill.active');
        if (!activePill) return;
        var crumb = activePill.querySelector('.cb-pill-crumb');
        if (crumb) {
            crumb.classList.add('folded');
        }
    }

    function resetHeaderBreadcrumbPill() {
        clearTimeout(crumbTimer);
        var pills = document.querySelectorAll('.cb-cat-pill');
        pills.forEach(function(pill) {
            pill.classList.remove('has-product-crumb');
            var crumb = pill.querySelector('.cb-pill-crumb');
            if (crumb) crumb.remove();
        });
    }

    window.openProductView = function(productId, productUrl, productName) {
        var drawer  = document.getElementById('cb-product-view');
        var overlay = document.getElementById('cb-product-overlay');
        var skeleton= document.getElementById('cb-pv-skeleton');
        var content = document.getElementById('cb-pv-content');
        var catalog = document.getElementById('cb-catalog');

        if (!drawer) return;

        // Persist catalog position
        if (catalog) {
            savedCatalogScrollTop = catalog.scrollTop;
        }
        savedRowIndex = state.currentRow;

        drawer.classList.remove('cb-single-mode-drawer', 'cb-single-mode-immersive', 'cb-single-mode-editorial', 'is-scrolled');
        drawer.classList.add('cb-single-mode-' + (SINGLE_DESIGN || 'drawer'));
        drawer.scrollTop = 0;
        drawer.classList.add('open');
        if (overlay) overlay.classList.add('open');
        if (skeleton) skeleton.style.display = 'flex';
        if (content) { content.style.display = 'none'; content.innerHTML = ''; }

        if (typeof updateEdgeArrows === 'function') updateEdgeArrows();

        var scrollArrow = document.getElementById('cb-scroll-indicator');
        if (scrollArrow) scrollArrow.classList.remove('hidden');

        // Update header pill breadcrumb
        updateHeaderBreadcrumbPill(productName, false);

        if (productUrl && window.history && window.history.pushState) {
            window.history.pushState({ cbProductView: true, productId: productId }, '', productUrl);
        }

        var formData = new FormData();
        formData.append('action', 'koux_get_product_detail');
        formData.append('product_id', productId);

        fetch(AJAX_URL, { method: 'POST', body: formData })
            .then(function(r) { return r.json(); })
            .then(function(res) {
                if (res.success && res.data) {
                    renderProductViewData(res.data);
                    updateHeaderBreadcrumbPill(res.data.name, true);
                }
            })
            .catch(function(e) {
                console.error('Error al obtener detalle del producto:', e);
            });
    };

    window.closeProductView = function(skipHistory) {
        var drawer  = document.getElementById('cb-product-view');
        var overlay = document.getElementById('cb-product-overlay');
        var catalog = document.getElementById('cb-catalog');

        if (drawer) {
            drawer.classList.remove('open', 'is-scrolled');
            drawer.style.transform = '';
            drawer.style.transition = '';
        }
        if (overlay) overlay.classList.remove('open');

        if (typeof updateEdgeArrows === 'function') updateEdgeArrows();

        // Reset breadcrumb pill
        resetHeaderBreadcrumbPill();

        // Restore catalog scroll position
        if (catalog && savedCatalogScrollTop > 0) {
            catalog.scrollTop = savedCatalogScrollTop;
        }
        if (typeof updateProgressDots === 'function') {
            updateProgressDots(savedRowIndex);
        }

        if (!skipHistory && window.history && window.history.state && window.history.state.cbProductView) {
            window.history.back();
        }
    };

    function renderProductViewData(data) {
        var skeleton= document.getElementById('cb-pv-skeleton');
        var content = document.getElementById('cb-pv-content');
        if (skeleton) skeleton.style.display = 'none';
        if (!content) return;

        var firstInStockVar = null;
        if (data.is_variable && data.variations && data.variations.length) {
            firstInStockVar = data.variations.find(function(v) { return v.is_in_stock; }) || data.variations[0];
        }
        currentActiveVariationId = firstInStockVar ? firstInStockVar.variation_id : null;

        var mainImg = data.gallery.length ? data.gallery[0] : null;
        var thumbsHtml = '';

        if (data.gallery && data.gallery.length > 0) {
            data.gallery.forEach(function(g, idx) {
                thumbsHtml += '<div class="cb-pv-thumb-item ' + (idx === 0 ? 'active' : '') + '" data-img-url="' + g.url + '" data-img-srcset="' + (g.srcset||'') + '">' +
                    '<img src="' + g.thumb + '" alt="' + g.alt + '">' +
                '</div>';
            });
        }

        var pricing = data.pricing || {};
        var priceCashHtml = pricing.cash_price ? '$' + pricing.cash_price : '';
        var priceInstHtml = pricing.installment_amount ? pricing.installments + ' pagos de $' + pricing.installment_amount : '';

        var attributesHtml = '';
        if (data.is_variable && data.attributes && data.attributes.length > 0) {
            data.attributes.forEach(function(attr) {
                attributesHtml += '<div class="cb-pv-size-section">';
                attributesHtml += '<div class="cb-pv-size-label"><span>SELECCIONAR ' + attr.name.toUpperCase() + ':</span>';
                if (data.size_chart_url) {
                    attributesHtml += '<button type="button" class="cb-pv-size-guide-btn" data-sc-url="' + data.size_chart_url + '">📏 Guía de Talles</button>';
                }
                attributesHtml += '</div>';
                attributesHtml += '<div class="cb-pv-size-pills">';

                attr.options.forEach(function(opt) {
                    var matchingVar = data.variations ? data.variations.find(function(v) {
                        return v.attributes && Object.values(v.attributes).some(function(val) {
                            return String(val).toLowerCase() === String(opt.slug).toLowerCase() || String(val).toLowerCase() === String(opt.name).toLowerCase();
                        });
                    }) : null;
                    var isOut = matchingVar && matchingVar.is_in_stock === false;
                    var isSelected = firstInStockVar && matchingVar && firstInStockVar.variation_id === matchingVar.variation_id;
                    var pillClasses = 'cb-pv-size-pill' + (isOut ? ' out-of-stock' : '') + (isSelected ? ' active' : '');
                    var disAttr = isOut ? ' disabled title="Sin stock"' : '';
                    attributesHtml += '<button type="button" class="' + pillClasses + '" data-slug="' + opt.slug + '"' + disAttr + '>' + opt.name + '</button>';
                });

                attributesHtml += '</div></div>';
            });
        } else if (data.size_chart_url) {
            attributesHtml += '<div class="cb-pv-size-section"><button type="button" class="cb-pv-size-guide-btn" data-sc-url="' + data.size_chart_url + '">📏 Guía de Medidas</button></div>';
        }

        var html = '' +
            /* ─── MOBILE STICKY STAGE SYSTEM (Morphing single elements) ─── */
            '<div class="cb-pv-m-wrapper">' +
                '<div class="cb-pv-snap-anchor" data-m-stage="1"></div>' +
                '<div class="cb-pv-snap-anchor cb-pv-m-stage3-anchor" data-m-stage="2">' +
                    '<div class="cb-pv-m-stage3-wrap">' +
                        '<h3 class="cb-pv-section-title">DETALLES Y DESCRIPCIÓN</h3>' +
                        '<div class="cb-pv-second-scroll-mobile">' +
                            (data.content_html || data.short_description || '<p>Sin descripción detallada disponible.</p>') +
                        '</div>' +
                    '</div>' +
                '</div>' +
                
                '<div class="cb-pv-m-sticky-ui is-stage-1">' +
                    '<div class="cb-pv-m-top-group">' +
                        '<div class="cb-pv-gallery-main">' +
                            (mainImg ? '<img class="cb-pv-main-img-el" src="' + mainImg.url + '" srcset="' + (mainImg.srcset||'') + '" alt="' + mainImg.alt + '">' : '') +
                        '</div>' +
                        '<div class="cb-pv-thumbs-container">' + thumbsHtml + '</div>' +
                    '</div>' +
                    '<div class="cb-pv-m-interaction-panel">' +
                        attributesHtml +
                        '<div class="cb-pv-cta-box">' +
                            '<button type="button" class="cb-pv-add-cart-btn" data-product-id="' + data.id + '" style="width:100%;">AÑADIR AL CARRITO</button>' +
                        '</div>' +
                    '</div>' +
                    '<div class="cb-pv-hero-summary-bar">' +
                        '<div class="cb-pv-hero-name-col">' +
                            '<span class="cb-pv-category-mini">' + (data.category_name || '') + '</span>' +
                            '<h2 class="cb-pv-title-mini">' + data.name + '</h2>' +
                        '</div>' +
                        '<div class="cb-pv-hero-price-col">' +
                            '<span class="cb-pv-price-cash-mini">' + priceCashHtml + '</span>' +
                            (priceInstHtml ? '<span class="cb-pv-price-inst-mini">' + priceInstHtml + '</span>' : '') +
                        '</div>' +
                    '</div>' +
                '</div>' +
            '</div>' +

            /* ─── DESKTOP STAGES (hidden on mobile) ─── */
            '<div class="cb-pv-dt-wrapper">' +
                '<section class="cb-pv-stage cb-pv-stage-1">' +
                    '<div class="cb-pv-dt-stage1-wrap">' +
                        '<div class="cb-pv-gallery-col">' +
                            '<div class="cb-pv-gallery-main">' +
                                (mainImg ? '<img class="cb-pv-main-img-el" src="' + mainImg.url + '" srcset="' + (mainImg.srcset||'') + '" alt="' + mainImg.alt + '">' : '') +
                            '</div>' +
                            '<div class="cb-pv-thumbs-dt">' + thumbsHtml + '</div>' +
                        '</div>' +
                        '<div class="cb-pv-details">' +
                            '<div class="cb-pv-details-header">' +
                                '<div class="cb-pv-category">' + (data.category_name || '') + '</div>' +
                                '<h1 class="cb-pv-title">' + data.name + '</h1>' +
                            '</div>' +
                            '<div class="cb-pv-price-card">' +
                                '<div class="cb-pv-price-cash">' + priceCashHtml + ' <span class="cb-pv-price-cash-label">en transferencia</span></div>' +
                                (priceInstHtml ? '<div class="cb-pv-price-inst">' + priceInstHtml + '</div>' : '') +
                            '</div>' +
                            (data.short_description ? '<div class="cb-pv-short-desc" style="font-size:14px; opacity:0.8; line-height:1.5;">' + data.short_description + '</div>' : '') +
                            attributesHtml +
                            '<div class="cb-pv-cta-box" style="margin-top:16px;">' +
                                '<button type="button" class="cb-pv-add-cart-btn" data-product-id="' + data.id + '" style="width:100%;">AÑADIR AL CARRITO</button>' +
                            '</div>' +
                        '</div>' +
                    '</div>' +
                '</section>' +
                '<section class="cb-pv-stage cb-pv-stage-2">' +
                    '<div class="cb-pv-dt-stage2-wrap">' +
                        '<div class="cb-pv-second-scroll">' +
                            (data.content_html || '') +
                        '</div>' +
                    '</div>' +
                '</section>' +
            '</div>';

        content.innerHTML = html;
        content.style.display = 'block';

        bindProductViewEvents(data);
    }

    window.openSizeChartModal = function(urlOrHtml) {
        var overlay = document.getElementById('koux-size-chart-overlay');
        if (!overlay) {
            overlay = document.createElement('div');
            overlay.id = 'koux-size-chart-overlay';
            overlay.className = 'koux-sc-overlay';
            overlay.setAttribute('role', 'dialog');
            overlay.innerHTML = '<div class="koux-sc-modal" style="background:rgba(14,14,14,0.92); backdrop-filter:blur(24px); -webkit-backdrop-filter:blur(24px); border:1px solid rgba(255,255,255,0.12); border-radius:16px; padding:24px; max-width:550px; width:90%; color:#fff; position:relative; box-shadow:0 20px 50px rgba(0,0,0,0.8);">' +
                '<button type="button" class="koux-sc-close" style="position:absolute; top:12px; right:12px; background:rgba(255,255,255,0.1); border:none; color:#fff; width:30px; height:30px; border-radius:50%; font-size:18px; cursor:pointer; display:flex; align-items:center; justify-content:center;">&times;</button>' +
                '<div id="koux-sc-body"></div>' +
            '</div>';
            document.body.appendChild(overlay);

            overlay.querySelector('.koux-sc-close').addEventListener('click', function() {
                overlay.classList.remove('koux-sc-visible');
            });
            overlay.addEventListener('click', function(e) {
                if (e.target === overlay) overlay.classList.remove('koux-sc-visible');
            });
        }

        var body = overlay.querySelector('#koux-sc-body');
        if (body) {
            if (urlOrHtml && (urlOrHtml.startsWith('http') || urlOrHtml.startsWith('/'))) {
                body.innerHTML = '<img src="' + urlOrHtml + '" alt="Tabla de Talles" style="max-width:100%; border-radius:8px; display:block; margin:0 auto;">';
            } else if (urlOrHtml) {
                body.innerHTML = urlOrHtml;
            } else {
                body.innerHTML = '<p style="text-align:center; opacity:0.7;">No hay tabla de talles disponible.</p>';
            }
        }

        overlay.classList.add('koux-sc-visible');

        // Unit toggles inside size guide modal
        overlay.querySelectorAll('.koux-sg-unit-btn').forEach(function(btn) {
            btn.addEventListener('click', function() {
                var unit = this.dataset.unit;
                overlay.querySelectorAll('.koux-sg-unit-btn').forEach(function(b) {
                    b.classList.remove('active');
                    b.style.background = 'transparent';
                    b.style.color = '#fff';
                });
                this.classList.add('active');
                this.style.background = '#c9a84c';
                this.style.color = '#000';

                var table = overlay.querySelector('.koux-size-table');
                if (table) {
                    table.dataset.currentUnit = unit;
                    table.querySelectorAll('td[data-cm]').forEach(function(td) {
                        td.textContent = (unit === 'in') ? td.dataset.in : td.dataset.cm;
                    });
                }
            });
        });
    };

    window.openImageZoom = function(src, srcset) {
        var overlay = document.getElementById('cb-img-zoom-overlay');
        if (!overlay) {
            overlay = document.createElement('div');
            overlay.id = 'cb-img-zoom-overlay';
            overlay.innerHTML = '<img>';
            document.body.appendChild(overlay);
            
            var closeZoom = function() {
                if (overlay.classList.contains('active')) {
                    overlay.classList.remove('active');
                }
            };
            overlay.addEventListener('click', closeZoom);
            window.addEventListener('wheel', closeZoom, {passive: true});
            window.addEventListener('touchmove', closeZoom, {passive: true});
        }
        var img = overlay.querySelector('img');
        img.src = src;
        if (srcset) img.srcset = srcset;
        
        // Trigger reflow
        void overlay.offsetWidth;
        overlay.classList.add('active');
    };

    function bindProductViewEvents(data) {
        var content = document.getElementById('cb-pv-content');
        if (!content) return;

        content.querySelectorAll('.cb-pv-thumb-item').forEach(function(thumb) {
            thumb.addEventListener('click', function() {
                var url = this.dataset.imgUrl;
                var srcset = this.dataset.imgSrcset;
                content.querySelectorAll('.cb-pv-thumb-item').forEach(function(t) {
                    t.classList.toggle('active', t.dataset.imgUrl === url);
                });
                content.querySelectorAll('.cb-pv-main-img-el').forEach(function(img) {
                    img.src = url;
                    if (srcset) img.srcset = srcset;
                });
            });
        });

        content.querySelectorAll('.cb-pv-main-img-el').forEach(function(mainImg) {
            mainImg.style.cursor = 'zoom-in';
            mainImg.addEventListener('click', function() {
                if (typeof window.openImageZoom === 'function') {
                    window.openImageZoom(this.src, this.srcset);
                }
            });
        });

        // Mobile Sticky Morphing Observer
        var viewDrawer = document.getElementById('cb-product-view');
        var stickyUi   = content.querySelector('.cb-pv-m-sticky-ui');
        var snapAnchors = content.querySelectorAll('.cb-pv-snap-anchor');

        if (stickyUi && snapAnchors.length > 0 && window.IntersectionObserver) {
            var mObserver = new IntersectionObserver(function(entries) {
                entries.forEach(function(entry) {
                    if (entry.isIntersecting) {
                        var stage = entry.target.dataset.mStage;
                        stickyUi.classList.remove('is-stage-1', 'is-stage-2', 'is-stage-3');
                        stickyUi.classList.add('is-stage-' + stage);
                    }
                });
            }, {
                root: viewDrawer,
                threshold: 0.4
            });

            snapAnchors.forEach(function(anchor) {
                mObserver.observe(anchor);
            });
        }

        content.querySelectorAll('.cb-pv-size-pill').forEach(function(pill) {
            pill.addEventListener('click', function() {
                if (this.classList.contains('out-of-stock') || this.classList.contains('disabled')) return;
                var slug = this.dataset.slug;
                
                // Toggle active ONLY within the same attribute group
                var parentGroup = this.closest('.cb-pv-size-pills');
                if (parentGroup) {
                    parentGroup.querySelectorAll('.cb-pv-size-pill').forEach(function(p) {
                        p.classList.remove('active');
                    });
                }
                this.classList.add('active');
                
                // Now gather all selected slugs from all groups
                var selectedSlugs = [];
                content.querySelectorAll('.cb-pv-size-pill.active').forEach(function(activePill) {
                    selectedSlugs.push(activePill.dataset.slug.toLowerCase());
                });

                if (data.variations) {
                    var found = data.variations.find(function(v) {
                        // Ensure this variation has all the selected slugs
                        return v.attributes && selectedSlugs.every(function(s) {
                            return Object.values(v.attributes).some(function(val) {
                                return String(val).toLowerCase() === s;
                            });
                        });
                    });
                    if (found) {
                        currentActiveVariationId = found.variation_id;
                    } else {
                        currentActiveVariationId = null; // Reset if invalid combination
                    }
                }
            });
        });

        content.querySelectorAll('.cb-pv-size-guide-btn').forEach(function(btn) {
            btn.addEventListener('click', function() {
                var url = this.dataset.scUrl;
                if (url && typeof window.openSizeChartModal === 'function') {
                    window.openSizeChartModal(url);
                } else if (url) {
                    window.open(url, '_blank');
                }
            });
        });

        content.querySelectorAll('.cb-pv-add-cart-btn').forEach(function(addBtn) {
            addBtn.addEventListener('click', function() {
                var allAddBtns = content.querySelectorAll('.cb-pv-add-cart-btn');

                var formData = new FormData();
                formData.append('action', 'koux_catalogo_add_to_cart');
                formData.append('nonce', NONCE);
                
                if (data.is_variable) {
                    if (!currentActiveVariationId) {
                        alert('Por favor selecciona una opción antes de añadir al carrito.');
                        return;
                    }
                    formData.append('product_id', data.id);
                    formData.append('variation_id', currentActiveVariationId);
                    
                    if (data.variations) {
                        var foundVar = data.variations.find(function(v) { return v.variation_id === currentActiveVariationId; });
                        if (foundVar && foundVar.attributes) {
                            for (var key in foundVar.attributes) {
                                formData.append(key, foundVar.attributes[key]);
                            }
                        }
                    }
                } else {
                    formData.append('product_id', data.id);
                }
                
                formData.append('quantity', 1);
                
                allAddBtns.forEach(function(b) { b.disabled = true; b.textContent = 'AÑADIENDO...'; });

                fetch(AJAX_URL, { method: 'POST', body: formData })
                    .then(function(r) { return r.json(); })
                    .then(function(res) {
                        if (res.success && res.data) {
                            var inner = document.getElementById('cb-side-cart-inner');
                            if (inner && res.data.html) {
                                inner.innerHTML = res.data.html;
                            }
                            // Update badge
                            var count = res.data.cart_count || 0;
                            
                            // Let's rely on initSideCartEvents's updateCartBadge or a global one
                            if (typeof window.updateCartBadgeGlobal === 'function') {
                                window.updateCartBadgeGlobal(count);
                            } else {
                                var cartBtn = document.getElementById('cb-cart');
                                if (cartBtn) {
                                    var badge = cartBtn.querySelector('.cb-cart-badge');
                                    if (count > 0) {
                                        if (!badge) { badge = document.createElement('span'); badge.className = 'cb-cart-badge'; cartBtn.appendChild(badge); }
                                        badge.textContent = count;
                                    } else if (badge) { badge.remove(); }
                                }
                            }
                        } else if (res.success === false) {
                            alert(res.data ? res.data.message : 'No se pudo añadir al carrito. Revise el stock y las opciones.');
                            allAddBtns.forEach(function(b) {
                                b.disabled = false;
                                b.textContent = 'AÑADIR AL CARRITO';
                            });
                            return;
                        }

                        allAddBtns.forEach(function(b) {
                            b.disabled = false;
                            b.textContent = '¡AÑADIDO!';
                            setTimeout(function() { b.textContent = 'AÑADIR AL CARRITO'; }, 2000);
                        });

                        if (typeof window.openSideCart === 'function') window.openSideCart();
                        if (window.jQuery && jQuery(document.body)) {
                            jQuery(document.body).trigger('wc_fragment_refresh');
                        }
                    })
                    .catch(function() {
                        allAddBtns.forEach(function(b) {
                            b.disabled = false;
                            b.textContent = 'AÑADIR AL CARRITO';
                        });
                        if (typeof window.openSideCart === 'function') window.openSideCart();
                    });
            });
        });

        // Deferred initialization for RevSlider 7 (SR7) in second scroll
        var secondScroll = content.querySelector('.cb-pv-second-scroll');
        if (secondScroll && window.IntersectionObserver) {
            var sr7Observer = new IntersectionObserver(function(entries, observer) {
                entries.forEach(function(entry) {
                    if (entry.isIntersecting) {
                        if (window.SR7 && typeof window.SR7.init === 'function') {
                            try { window.SR7.init(); } catch(e){}
                        }
                        if (window.jQuery) {
                            try { jQuery(window).trigger('resize'); } catch(e){}
                        }
                        observer.unobserve(entry.target);
                    }
                });
            }, { rootMargin: '100px 0px' });
            sr7Observer.observe(secondScroll);
        }
    }

    function initProductViewEvents() {
        var overlay = document.getElementById('cb-product-overlay');
        var closeBtn= document.getElementById('cb-product-view-close');
        var viewDrawer = document.getElementById('cb-product-view');
        var logoLink = document.getElementById('cb-logo-link') || document.querySelector('#cb-logo a');

        if (overlay) overlay.addEventListener('click', function() { closeProductView(); });
        if (closeBtn) closeBtn.addEventListener('click', function() { closeProductView(); });

        if (logoLink) {
            logoLink.addEventListener('click', function(e) {
                if (viewDrawer && viewDrawer.classList.contains('open')) {
                    e.preventDefault();
                    e.stopPropagation();
                    closeProductView();
                }
            }, true);
        }

        // Gesture Touch: Swipe horizontal a la derecha con arrastre fluido para cerrar la vista del producto
        if (viewDrawer) {
            var pvTouchStartX = 0;
            var pvTouchStartY = 0;
            var pvIsHorizontal = false;
            var pvIsLocked = false;

            viewDrawer.addEventListener('touchstart', function(e) {
                if (e.touches.length === 1) {
                    pvTouchStartX = e.touches[0].clientX;
                    pvTouchStartY = e.touches[0].clientY;
                    pvIsHorizontal = false;
                    pvIsLocked = false;
                }
            }, { passive: true });

            viewDrawer.addEventListener('touchmove', function(e) {
                if (e.touches.length !== 1 || pvIsLocked) return;
                var currentX = e.touches[0].clientX;
                var currentY = e.touches[0].clientY;
                var diffX = currentX - pvTouchStartX;
                var diffY = currentY - pvTouchStartY;

                if (!pvIsHorizontal && !pvIsLocked) {
                    if (Math.abs(diffY) > 12 && Math.abs(diffY) > Math.abs(diffX)) {
                        pvIsLocked = true;
                        return;
                    }
                    if (Math.abs(diffX) > 15 && Math.abs(diffX) > Math.abs(diffY) * 1.2) {
                        pvIsHorizontal = true;
                    }
                }

                if (pvIsHorizontal) {
                    viewDrawer.style.transition = 'none';
                    viewDrawer.style.transform = 'translateX(' + diffX + 'px)';
                }
            }, { passive: true });

            viewDrawer.addEventListener('touchend', function(e) {
                if (pvIsHorizontal) {
                    var diffX = 0;
                    if (e.changedTouches.length === 1) {
                        diffX = e.changedTouches[0].clientX - pvTouchStartX;
                    }
                    if (Math.abs(diffX) > 55) {
                        closeProductView();
                    } else {
                        viewDrawer.style.transition = 'transform 0.35s cubic-bezier(0.16, 1, 0.3, 1)';
                        viewDrawer.style.transform = 'translateX(0)';
                    }
                }
                pvIsHorizontal = false;
                pvIsLocked = false;
            }, { passive: true });

            viewDrawer.addEventListener('scroll', function() {
                var isScrolled = viewDrawer.scrollTop > 35;
                viewDrawer.classList.toggle('is-scrolled', isScrolled);
                if (isScrolled) {
                    foldHeaderBreadcrumbPill();
                }

                var scrollArrow = document.getElementById('cb-scroll-indicator');
                if (scrollArrow) {
                    var isAtEnd = (viewDrawer.scrollTop + viewDrawer.clientHeight) >= (viewDrawer.scrollHeight - 50);
                    scrollArrow.classList.toggle('hidden', isAtEnd);
                }
            }, { passive: true });
        }

        document.addEventListener('click', function(e) {
            var cardLink = e.target.closest('.cb-card__link, .cb-card');
            if (cardLink) {
                var pId = cardLink.dataset.productId || cardLink.getAttribute('data-product-id');
                if (pId) {
                    e.preventDefault();
                    var pUrl = cardLink.getAttribute('href') || '';
                    var titleEl = cardLink.querySelector('.cb-card__title');
                    var pName = titleEl ? titleEl.textContent.trim() : '';
                    openProductView(pId, pUrl, pName);
                }
            }
        });

        window.addEventListener('popstate', function(e) {
            var view = document.getElementById('cb-product-view');
            if (view && view.classList.contains('open')) {
                closeProductView(true);
            }
        });
    }

    // ─── Side Page Drawer (Páginas Estáticas de WP & Índice) ──────────────────
    window.openSidePage = function(pageUrl) {
        var sidePage    = document.getElementById('cb-side-page');
        var pageOverlay = document.getElementById('cb-page-overlay');
        var pageIframe  = document.getElementById('cb-page-iframe');

        var targetUrl = pageUrl || HOME_URL;
        if (targetUrl) {
            var sep = targetUrl.indexOf('?') !== -1 ? '&' : '?';
            var urlToLoad = targetUrl + (targetUrl.indexOf('cb_raw_home') === -1 ? (sep + 'cb_raw_home=1') : '');
            if (pageIframe && pageIframe.src !== urlToLoad) {
                pageIframe.src = urlToLoad;
            }
        }

        if (sidePage) sidePage.classList.add('open');
        if (pageOverlay) pageOverlay.classList.add('open');
    };

    window.closeSidePage = function() {
        var sidePage    = document.getElementById('cb-side-page');
        var pageOverlay = document.getElementById('cb-page-overlay');
        if (sidePage) sidePage.classList.remove('open');
        if (pageOverlay) pageOverlay.classList.remove('open');
        var logoEl = document.getElementById('cb-logo');
        if (logoEl) logoEl.classList.remove('active');
    };

    window.openSideIndex = function() {
        document.querySelectorAll('.cb-cat-pill').forEach(function(p) { p.classList.remove('active'); });
        var logoEl = document.getElementById('cb-logo');
        if (logoEl) logoEl.classList.add('active');
        openSidePage(HOME_URL);
    };

    window.closeSideIndex = function() {
        closeSidePage();
    };

    function initSidePageEvents() {
        var sidePage    = document.getElementById('cb-side-page');
        var pageOverlay = document.getElementById('cb-page-overlay');
        var pageClose   = document.getElementById('cb-side-page-close');
        var logoLink     = document.getElementById('cb-logo-link') || document.querySelector('#cb-logo a');

        if (logoLink) {
            logoLink.addEventListener('click', function(e) {
                e.preventDefault();
                openSideIndex();
                if (typeof showCategoryHUD === 'function') showCategoryHUD('Inicio');
                if (typeof updateEdgeArrows === 'function') updateEdgeArrows();
            });
        }

        if (pageOverlay) pageOverlay.addEventListener('click', closeSidePage);
        if (pageClose) pageClose.addEventListener('click', closeSidePage);

        // Ocultar encabezados dentro del iframe de las páginas de WP / Índice
        var pageIframe = document.getElementById('cb-page-iframe');
        if (pageIframe) {
            pageIframe.addEventListener('load', function() {
                try {
                    var doc = pageIframe.contentDocument || pageIframe.contentWindow.document;
                    if (doc) {
                        var style = doc.createElement('style');
                        style.innerHTML = 'header, #cb-header, #site-header, .site-header, #masthead, .elementor-location-header, .wh-header, nav.main-navigation, footer, .site-footer { display: none !important; } body, html { padding-top: 0 !important; margin-top: 0 !important; background: transparent !important; }';
                        doc.head.appendChild(style);
                    }
                } catch(err) {}
            });
        }

        // Gesture Touch: Deslizar a la izquierda/derecha para navegar entre píldoras
        var pageTouchStartX = 0;
        var pageTouchStartY = 0;
        if (sidePage) {
            sidePage.addEventListener('touchstart', function(e) {
                if (e.touches.length === 1) {
                    pageTouchStartX = e.touches[0].clientX;
                    pageTouchStartY = e.touches[0].clientY;
                }
            }, { passive: true });

            sidePage.addEventListener('touchend', function(e) {
                if (e.changedTouches.length === 1) {
                    var endX = e.changedTouches[0].clientX;
                    var endY = e.changedTouches[0].clientY;
                    var diffX = endX - pageTouchStartX;
                    var diffY = endY - pageTouchStartY;

                    if (Math.abs(diffX) > 45 && Math.abs(diffX) > Math.abs(diffY) * 1.8) {
                        var pills = Array.from(document.querySelectorAll('.cb-cat-pill'));
                        var activeIdx = pills.findIndex(function(p) { return p.classList.contains('active'); });

                        if (diffX < 0 && activeIdx >= 0 && activeIdx < pills.length - 1) {
                            pills[activeIdx + 1].click();
                        } else if (diffX > 0) {
                            if (activeIdx > 0) {
                                pills[activeIdx - 1].click();
                            } else {
                                closeSidePage();
                            }
                        }
                    }
                }
            }, { passive: true });
        }
    }

    // ─── Side Cart Interactivity & AJAX ───────────────────────────────────────
    window.openSideCart = function() {
        var sideCart    = document.getElementById('cb-side-cart');
        var cartOverlay = document.getElementById('cb-cart-overlay');
        if (sideCart) sideCart.classList.add('open');
        if (cartOverlay) cartOverlay.classList.add('open');
    };

    window.closeSideCart = function() {
        var sideCart    = document.getElementById('cb-side-cart');
        var cartOverlay = document.getElementById('cb-cart-overlay');
        if (sideCart) sideCart.classList.remove('open');
        if (cartOverlay) cartOverlay.classList.remove('open');
    };

    function initSideCartEvents() {
        var sideCart    = document.getElementById('cb-side-cart');
        var cartOverlay = document.getElementById('cb-cart-overlay');
        var cartBtn     = document.getElementById('cb-cart');

        if (cartBtn) {
            cartBtn.addEventListener('click', function(e) {
                e.preventDefault();
                openSideCart();
            });
        }

        if (cartOverlay) {
            cartOverlay.addEventListener('click', closeSideCart);
        }

        // Gesture Touch: Deslizar de izquierda a derecha sobre el carrito para cerrarlo y volver al catálogo
        var cartTouchStartX = 0;
        var cartTouchStartY = 0;
        if (sideCart) {
            sideCart.addEventListener('touchstart', function(e) {
                if (e.touches.length === 1) {
                    cartTouchStartX = e.touches[0].clientX;
                    cartTouchStartY = e.touches[0].clientY;
                }
            }, { passive: true });

            sideCart.addEventListener('touchend', function(e) {
                if (e.changedTouches.length === 1) {
                    var endX = e.changedTouches[0].clientX;
                    var endY = e.changedTouches[0].clientY;
                    var diffX = endX - cartTouchStartX;
                    var diffY = endY - cartTouchStartY;

                    // Deslizar a la derecha para cerrar (Swipe back)
                    if (diffX > 45 && Math.abs(diffX) > Math.abs(diffY)) {
                        closeSideCart();
                    }
                }
            }, { passive: true });
        }

        document.addEventListener('keydown', function(e) {
            if (e.key === 'Escape') closeSideCart();
        });

        document.addEventListener('click', function(e) {
            if (e.target.closest('#cb-side-cart-close') || e.target.closest('#cb-side-cart-close-btn')) {
                closeSideCart();
            }

            var qtyBtn = e.target.closest('.cb-cart-qty-btn');
            if (qtyBtn) {
                var key = qtyBtn.dataset.key;
                var qty = parseInt(qtyBtn.dataset.qty, 10);
                updateCartQty(key, qty);
            }

            var removeBtn = e.target.closest('.cb-side-cart-remove');
            if (removeBtn) {
                var key = removeBtn.dataset.key;
                removeCartItem(key);
            }
        });

        function updateCartQty(key, qty) {
            var formData = new FormData();
            formData.append('action', 'koux_catalogo_cart_update_qty');
            formData.append('nonce', NONCE);
            formData.append('key', key);
            formData.append('qty', qty);

            fetch(AJAX_URL, { method: 'POST', body: formData })
                .then(function(res) { return res.json(); })
                .then(function(data) {
                    if (data.success) {
                        var inner = document.getElementById('cb-side-cart-inner');
                        if (inner) inner.innerHTML = data.data.html;
                        updateCartBadge(data.data.cart_count);
                        if (window.jQuery && jQuery(document.body)) {
                            jQuery(document.body).trigger('wc_fragment_refresh');
                        }
                    }
                })
                .catch(function(err) { console.error(err); });
        }

        function removeCartItem(key) {
            var formData = new FormData();
            formData.append('action', 'koux_catalogo_cart_remove_item');
            formData.append('nonce', NONCE);
            formData.append('key', key);

            fetch(AJAX_URL, { method: 'POST', body: formData })
                .then(function(res) { return res.json(); })
                .then(function(data) {
                    if (data.success) {
                        var inner = document.getElementById('cb-side-cart-inner');
                        if (inner) inner.innerHTML = data.data.html;
                        updateCartBadge(data.data.cart_count);
                        if (window.jQuery && jQuery(document.body)) {
                            jQuery(document.body).trigger('wc_fragment_refresh');
                        }
                    }
                })
                .catch(function(err) { console.error(err); });
        }

        window.updateCartBadgeGlobal = function(count) {
            var cartBtn = document.getElementById('cb-cart');
            if (!cartBtn) return;
            var badge = cartBtn.querySelector('.cb-cart-badge');
            if (count > 0) {
                if (!badge) {
                    badge = document.createElement('span');
                    badge.className = 'cb-cart-badge';
                    cartBtn.appendChild(badge);
                }
                badge.textContent = count;
            } else if (badge) {
                badge.remove();
            }
        };

        function updateCartBadge(count) {
            window.updateCartBadgeGlobal(count);
        }

        if (window.jQuery) {
            jQuery(document.body).on('wc_fragment_refresh', function() {
                if (typeof window.refreshCheckoutView === 'function') {
                    window.refreshCheckoutView();
                }
            });
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initApp);
    } else {
        initApp();
    }

})();
</script>

<!-- ─── Side Cart Drawer HTML Structure ──────────────────────────────────── -->
<div id="cb-cart-overlay" class="cb-cart-overlay"></div>
<aside id="cb-side-cart" class="cb-side-cart" aria-label="Carrito de compras">
    <div id="cb-side-cart-inner">
    </div>
</aside>

<!-- ─── Off-Canvas Side Page HTML Structure (Páginas Estáticas WP & Índice) ─── -->
<div id="cb-page-overlay" class="cb-overlay"></div>
<aside id="cb-side-page" class="cb-side-index" role="dialog" aria-label="Página de Contenido" aria-modal="true">
    <button id="cb-side-page-close" aria-label="Volver al catálogo" title="Volver al catálogo (Esc / Swipe →)">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
            <line x1="18" y1="6" x2="6" y2="18"></line>
            <line x1="6" y1="6" x2="18" y2="18"></line>
        </svg>
    </button>
    <div id="cb-side-page-inner" style="width:100%; height:100%; flex:1; overflow:hidden;">
        <iframe id="cb-page-iframe" src="about:blank" title="Página de Contenido" style="width:100%; height:100%; border:none; background:#0a0a0a;"></iframe>
    </div>
</aside>

<!-- ─── Off-Canvas Single Product SPA View Structure ──────────────────────── -->
