# Gestión PrintChska

App móvil para llevar el control de ventas de impresión 3D.

- **Calculadora 3D**: costo por filamento (g × $/kg), luz (h × W × $/kWh), desgaste de máquina, insumos, mano de obra y % de fallas. Sugiere precio según tu margen y comisión.
- **Inversiones**: impresora (en cuotas o contado), filamento, luz, insumos, otros. Botón "Pagué una cuota".
- **Ventas**: ganancia de cada venta; también "Uso personal" a $0 (registra lo consumido sin contar como ingreso).
- **Recupero de inversión**: lo cobrado en ventas ÷ lo ya pagado de tus inversiones.

## Archivos
- `app.html`: fuente (publicada como Artifact de Claude, guarda en tu cuenta).
- `index.html`: versión instalable (generada con `./build.sh`), guarda en el navegador. Publicada en GitHub Pages: https://romerobrai-rgb.github.io/comparador-precios/gestion-printchska/
- Exportar/Importar copia de seguridad en JSON desde Ajustes.
