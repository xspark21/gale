# ¿De que trata este branch?

Es un prototipo de aplicacion para el usuario sobre alertas de contaminación atmosferíca para santiago

# ¿Como cambiar para los distintos estados (emergencia, pre-emergencía, etc)?

Abre una terminal y ejecuta:

Windows (PowerShell):
```bash
$env:TOKEN_ACTUALIZACION="MI_CLAVE"
python prototipo_calidad_aire.py
```

Mac/Linux:
```bash
export TOKEN_ACTUALIZACION="MI_CLAVE"
python prototipo_calidad_aire.py 
```

Luego en otra terminal:

```bash
python enviar_escenario.py emergencia
```

cambiar "emergencia" por algunas de las otras opciones que aparecen ver con :

```bash
python enviar_escenario.py --lista
```

Salida:

|alerta|          Invierno: episodio de Alerta  (3 días)|
|emergencia|      Invierno: episodio de Emergencia  (3 días)|
|otono|           Otoño con ventilación regular  (3 días)|
|preemergencia|   Invierno: episodio de Preemergencia  (3 días)|
|verano|          Verano despejado  (3 días)|


