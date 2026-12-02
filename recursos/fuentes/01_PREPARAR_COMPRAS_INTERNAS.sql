-- COMPRAS02 V6: historicos academicos de solicitudes por importe total declarado.
-- Ejecutar manualmente en un proyecto Neon de practica; UNA SOLA TABLA.
-- El chatbot consulta mediante SELECT y no escribe borradores en PostgreSQL.
CREATE TABLE IF NOT EXISTS public.solicitudes_compras_demo (
 id_solicitud INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 codigo_usuario VARCHAR(12) NOT NULL CHECK (codigo_usuario IN ('DEMO01','DEMO02','DEMO03')),
 centro_costo VARCHAR(5) NOT NULL CHECK (centro_costo IN ('CC10','CC20','CC30')),
 descripcion_compra VARCHAR(200) NOT NULL,
 importe_solicitado NUMERIC(12,2) NOT NULL CHECK (importe_solicitado >= 0.01),
 justificacion VARCHAR(220) NOT NULL,
 estado VARCHAR(32) NOT NULL CHECK (estado IN ('BORRADOR_PENDIENTE','REVISION_HUMANA')),
 fecha_registro DATE NOT NULL
);

-- Cuatro historicos ilustrativos; la condicion evita duplicarlos al repetir el script.
INSERT INTO public.solicitudes_compras_demo
 (codigo_usuario,centro_costo,descripcion_compra,importe_solicitado,justificacion,estado,fecha_registro)
SELECT v.codigo_usuario,v.centro_costo,v.descripcion_compra,v.importe_solicitado,
       v.justificacion,v.estado,v.fecha_registro
FROM (VALUES
 ('DEMO01','CC10','Accesorios de estaciones comerciales',2400.00,'Renovar estaciones de venta','BORRADOR_PENDIENTE',DATE '2026-10-14'),
 ('DEMO01','CC10','Equipos de oficina de Ventas',2700.00,'Habilitar puestos comerciales','REVISION_HUMANA',DATE '2026-10-10'),
 ('DEMO02','CC20','Accesorios de sala de reuniones',4950.00,'Mejorar reuniones hibridas','BORRADOR_PENDIENTE',DATE '2026-10-11'),
 ('DEMO03','CC30','Mobiliario administrativo',1900.00,'Renovar puestos de administracion','REVISION_HUMANA',DATE '2026-10-12')
) AS v(codigo_usuario,centro_costo,descripcion_compra,importe_solicitado,justificacion,estado,fecha_registro)
WHERE NOT EXISTS (
 SELECT 1 FROM public.solicitudes_compras_demo t
 WHERE t.codigo_usuario=v.codigo_usuario
   AND t.centro_costo=v.centro_costo
   AND t.descripcion_compra=v.descripcion_compra
   AND t.fecha_registro=v.fecha_registro
);

SELECT id_solicitud,codigo_usuario,centro_costo,descripcion_compra,
       importe_solicitado,justificacion,estado,fecha_registro
FROM public.solicitudes_compras_demo
ORDER BY fecha_registro DESC,id_solicitud DESC;
