# Whisper base contra Whisper ajustado

## Qué eran las tres vías

“Punta a punta” quería decir: entra un audio y sale una jugada (UCI). La calificación es si esa jugada es la correcta, no si el texto se parece a lo dicho.

Las tres vías eran tres recorridos hasta esa misma jugada, con el mismo audio de prueba:

- Whisper base oye, las reglas convierten el texto en jugada.
- Whisper base oye, Gemini convierte el texto en jugada.
- Whisper ajustado oye, las reglas convierten el texto en jugada.

Eso mezcla dos preguntas. Whisper responde “¿qué se oyó?”. Gemini y las reglas responden “¿qué jugada es esta frase?”. Para esta problemática basta el primer par: el mismo audio pasa por Whisper base y por Whisper ajustado.

## Para qué está el LLM

Gemini no juega la partida. En `ui/tablero_v3.py`, `aplicar_frase` mueve con las reglas de `interprete/reglas.py`. El botón “Comparar con el modelo” llama a `interprete/llm.py` y, si propone una jugada, solo escribe “El modelo elige e2e4”. No la ejecuta.

Gemini recibe texto y la lista de jugadas legales. No recibe el wav. Sirve para ver si un modelo de lenguaje entiende una frase de ajedrez ya escrita. No mejora el oído, así que no aporta a “ajustar Whisper para que entienda mejor”. Se queda en el programa como comparación lateral y fuera de la hipótesis del reporte.

## Problemática

Un reconocedor general (`faster-whisper`, modelo `base`, local, en `voz/transcriptor.py`) falla en órdenes cortas de ajedrez en español: nombres de pieza, casillas, “enroque”, capturas y confusiones como “cabello” o “reina”. Quien juega por voz (manos ocupadas o con dificultad para usar el ratón) se queda con una frase mal oída y la jugada no sale.

La propuesta es ajustar ese mismo tipo de modelo con grabaciones del dominio y medir, en audios que no entraron al entrenamiento, si el texto y la jugada resultante mejoran respecto del `base` sin ajustar. Las reglas ya existentes traducen el texto a una jugada legal; son el uso de la transcripción, no el modelo que se entrena. `faster-whisper` solo ejecuta: el ajuste se hace con el Whisper de entrenamiento y los audios de prueba se transcriben con los dos modelos.

## Dónde entrenar

Puede ser en esta PC o en Colab. Colab conviene cuando no hay una GPU NVIDIA: ajustar Whisper `base` solo con CPU es lento, aunque con unas decenas de clips cortos es posible. En Colab el modelo no se queda para usarlo desde el juego. Al terminar se descarga la carpeta del peso (o un zip) a la PC. Esos archivos son el modelo ajustado y se cargan en local. Si se cierra la sesión de Colab sin descargar, el disco temporal se borra y hay que entrenar otra vez.

## Qué hay que hacer

1. Armar dos conjuntos que no se mezclen. Entrenamiento: varias tomas de órdenes como las de `FRASES_AUDIO` en `evaluacion/correr.py` (“peón e4”, “caballo f3”, “enroque corto”, “peón come d5”, “reina d4”, “caballo de b8 a c6”). Prueba: otras tomas, dichas otra vez, que no se usen para entrenar. Conviene incluir frases en las que el `base` ya se equivoca. Unas decenas de clips cortos alcanzan para un experimento de curso.
2. Entrenar en la PC o en Colab el Whisper `base` unas pocas épocas, con el texto correcto de cada clip. Guardar el peso y, si fue en Colab, descargarlo.
3. Transcribir cada wav de prueba con el `base` y con el ajustado. Pasar cada texto por `normalizar` y por `interpretar` de las reglas, en la posición de ajedrez que corresponda a esa frase.
4. Anotar, por modelo: aciertos de texto (después de normalizar) y aciertos de jugada. Esas dos cifras son la tabla de resultados. El audio sintético de Windows que genera `evaluar_audio` no sirve como prueba en español: la voz instalada puede ser inglesa.
5. Redactar el PDF `IA_PF_Equipo#.pdf` con la plantilla IEEE Access: abstract (150 a 250 palabras), introducción (problema, contexto, población), metodología (herramientas y el ajuste), resultados (la tabla de los dos modelos), conclusiones (qué mejoró, qué no, y qué quedaría: más voces, más frases, un modelo más grande) y referencias. Gemini se menciona como componente que interpreta texto, fuera del experimento de oído.
6. Grabar el video de 10 a 15 minutos, nombre `IA_PF_Equipo#`, con todos. Mostrar la partida por voz, un audio en el que el `base` falla y el ajustado acierta, y la tabla.

El tablero de Pygame puede seguir con el `base`. Meter el peso ajustado en la ventana no cambia la comparación.
