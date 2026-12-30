---
title: "9.20 · R180 · A placa dirige o robô simulado"
description: "O robô ainda não está montado, a placa já está na mesa e eu queria saber se o programa dela funciona. Solução: enganar a placa. O MuJoCo finge ser o robô, manda…"
---

O robô ainda não está montado, a placa já está na mesa e eu queria saber se o programa dela funciona. Solução: enganar a placa. O MuJoCo finge ser o robô, manda leituras de sensores falsas pela USB, e o ESP32 responde com o torque das rodas. Ele acha que está se equilibrando.

Isso é um [HIL](/robo-real/tempo-real/#dois-jeitos-de-fazer-hil), e dá para fazer com um cabo. Só que há uma pegadinha que quase todo mundo descobre tarde: **quem espera quem?**

**Antes de começar:** [Tempo real, SIL e HIL](/robo-real/tempo-real/), [ESP32: escolher e programar](/robo-real/esp32/) e [A mensagem chegou inteira?](/robo-real/mensagem-inteira/).

## Quem faz o quê

```mermaid
flowchart LR
  M["Computador<br/>MuJoCo faz o robô"] -->|"sensores e pedido"| E["ESP32<br/>estima, decide, limita"]
  E -->|"torque e servos"| M
  M -->|"31 vezes por segundo"| P["Painel no terminal"]
```

A regra que faz o teste valer: **a placa só recebe o que um sensor de verdade daria**. Nada de posição perfeita vinda do simulador. Ela lê IMU e encoders com ruído, estima a velocidade e a posição sozinha, e decide. O mesmo código vai para o robô, trocando só de onde vêm as leituras.

![O robô simulado sobre a rampa verde, com o ESP32 no comando pela USB](/midia/r180-placa-pilotar.png)

_O ESP32 roda o LQR, e o MuJoCo mostra o resultado. Leonardo Araujo dos Santos, CC BY 4.0._

## Uma conversa de duas frases

Tudo vai na moldura do [capítulo anterior](/robo-real/mensagem-inteira/): dois bytes de início, tipo, tamanho, conteúdo e CRC. Bastam cinco tipos:

| Tipo | Quem manda | O que diz |
| --- | --- | --- |
| 1 · início | computador | "novo ensaio, com este controlador" |
| 2 · passo | computador | número do passo, sensores e pedido |
| 3 · saída | placa | número do passo, torque, servos e tempo da conta |
| 4 · erro | placa | "esse passo está fora de ordem" |
| 5 · meio passo | computador | leituras no meio do ciclo, para os clássicos, que decidem a cada 4 ms |

**Cabe no tempo?** A mensagem de passo leva 152 bytes de conteúdo e 6 de moldura. A de saída, 64 e 6. São 228 bytes por ciclo, ou 2.280 bits, já com os bits de início e fim de cada byte. A 921.600 bits por segundo, dá **2,5 ms**. Some a conta da rede do R180, 4,0 ms em média, e já são 6,5 de um ciclo de 8. O cabo gasta mais da metade do que gasta a rede neural.

A conta à mão é otimista. O cronômetro, em 8.000 decisões com a primeira versão do programa:

| Rede do R180, pela USB | Conta à mão | Medido |
| --- | --- | --- |
| média | 6,5 ms | **7,3 ms** |
| três em cada quatro decisões | 6,0 ms | 6,8 ms |
| a quarta, em que a memória também anda | 7,9 ms | **8,9 ms** |

Uns 0,8 a 1 ms somem na USB e no sistema operacional. E olhe a última linha: a média cabe nos 8 ms, e **uma em cada quatro decisões não cabe**. Quem só olha a média não vê.

O conserto foi [fatiar a conta da memória](/robo-real/esp32/#conta-pesada-não-precisa-rodar-todo-ciclo) entre as quatro decisões. A média continuou igual, 7,4 ms, e as decisões acima de 8 ms caíram de 25% para 1,4%.

Aqui o robô não sente, porque o simulador espera, como você vai ver já já. No robô de verdade esse cabo não existe: a placa lê os sensores direto.

Aqui está a moldura, em Python, com uma mensagem pequena:

```python
import struct
import numpy as np
from scipy.linalg import expm, solve_discrete_are

def crc16(dados, crc=0xFFFF):
    for byte in dados:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1 ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc

PASSO, SAIDA = 2, 3

def montar(tipo, conteudo):
    miolo = bytes([tipo, len(conteudo)]) + conteudo
    return b"\xA5\x5A" + miolo + crc16(miolo).to_bytes(2, "big")

def abrir(quadro):
    """Devolve (tipo, conteúdo), ou None se a mensagem chegou estragada."""
    if len(quadro) < 6 or quadro[:2] != b"\xA5\x5A" or crc16(quadro[2:]) != 0:      # com o CRC junto, a conta dá zero
        return None
    return quadro[2], quadro[4:-2]

quadro = montar(PASSO, struct.pack("<If", 1, 0.05))
print("na linha: ", quadro.hex(" "))
print("inteiro:  ", abrir(quadro))
estragado = bytearray(quadro)
estragado[8] ^= 0x10                                         # um bit virou no caminho
print("estragado:", abrir(bytes(estragado)))
```

```text
na linha:  a5 5a 02 08 01 00 00 00 cd cc 4c 3d 27 74
inteiro:   (2, b'\x01\x00\x00\x00\xcd\xccL=')
estragado: None
```

## E se a mensagem se perder?

Mande de novo. Parece óbvio, e tem uma armadilha: talvez a placa **tenha** recebido, e quem se perdeu foi a resposta. Se ela guarda alguma memória e pensa duas vezes sobre o mesmo instante, a memória anda dois passos, e o robô, um. A partir daí os dois vivem em mundos diferentes.

O conserto cabe numa linha: cada passo tem um **número**. Se chegar um repetido, a placa devolve a resposta guardada, sem pensar. Isso tem nome feio, **idempotência**: fazer duas vezes dá no mesmo que fazer uma. É a mesma ideia do botão de elevador.

```python
m, M, r, l, I, g = 0.29332, 0.02268, 0.03, 0.081759, 4.70073e-4, 9.81
T, TETO = 0.004, 0.025
D = np.array([[m + 1.5 * M, m * l], [m * l, I + m * l**2]])
bloco = np.zeros((5, 5))
bloco[0, 1] = bloco[2, 3] = 1
bloco[[1, 3], 2] = np.linalg.solve(D, [0, m * g * l])
bloco[[1, 3], 4] = np.linalg.solve(D, [2 / r, -2])
exato = expm(bloco * T)
A, B = exato[:4, :4], exato[:4, 4]
Q, R = np.diag(1 / np.square([0.10, 0.20, np.radians(3), 1.0])), 1 / 0.0125**2
P = solve_discrete_are(A, B[:, None], Q, np.array([[R]]))
K = B @ P @ A / (R + B @ P @ B)

class Placa:
    """O papel do ESP32: recebe bytes, devolve bytes. Aqui dentro ninguém vê o simulador."""
    def __init__(self):
        self.ultimo, self.resposta = 0, b""

    def recebe(self, quadro):
        lido = abrir(quadro)
        if lido is None:
            return b""                                       # estragada: silêncio
        passo, *estado = struct.unpack("<I4f", lido[1])
        if passo == self.ultimo + 1:                         # passo novo: pensa
            torque = float(np.clip(-K @ estado, -TETO, TETO))
            self.ultimo, self.resposta = passo, montar(SAIDA, struct.pack("<If", passo, torque))
        return self.resposta                                 # repetido: a mesma resposta, sem pensar de novo

def ensaio(chance_de_estragar, passos=1500):
    rng = np.random.default_rng(0)
    placa, estado, repetidas = Placa(), np.array([0.0, 0.0, np.radians(4), 0.0]), 0
    for passo in range(1, passos + 1):
        quadro = montar(PASSO, struct.pack("<I4f", passo, *estado))
        while True:                                          # o mundo fica parado até a resposta chegar
            no_cabo = bytearray(quadro)
            if rng.random() < chance_de_estragar:
                no_cabo[rng.integers(len(no_cabo))] ^= 1 << rng.integers(8)
            volta = placa.recebe(bytes(no_cabo))
            if volta:
                break
            repetidas += 1                                   # sem resposta: manda de novo, igual
        torque = struct.unpack("<If", abrir(volta)[1])[1]
        estado = A @ estado + B * torque
    return estado, repetidas

for chance in (0, 0.01, 0.20):
    estado, repetidas = ensaio(chance)
    print(f"{chance:4.0%} de mensagens estragadas: {repetidas:3} repetidas, termina a {1000 * estado[0]:.4f} mm do ponto")
```

```text
0% de mensagens estragadas:   0 repetidas, termina a -0.0013 mm do ponto
  1% de mensagens estragadas:  19 repetidas, termina a -0.0013 mm do ponto
 20% de mensagens estragadas: 404 repetidas, termina a -0.0013 mm do ponto
```

Uma em cada cinco mensagens estragada, 404 repetições, e o robô termina no mesmo lugar, até a quarta casa. Bom demais para ser verdade? É. Olhe o comentário no meio do laço: *o mundo fica parado até a resposta chegar*.

## Quem espera quem?

No programa acima, o simulador é educado. Ele congela o robô no ar e espera a placa pensar. O robô de verdade não faz essa gentileza: enquanto a resposta não vem, o torque **velho** continua empurrando.

O programa agora faz os dois jeitos, com a mesma placa cada vez mais lenta:

```python
def ao_vivo(demora_ms, espera, segundos=6):
    """O mesmo robô, com uma placa que demora. Quando o mundo não espera, o torque velho continua valendo."""
    fino = expm(bloco * 0.001)                               # o mundo anda de 1 em 1 ms
    estado, torque, a_caminho, passos = np.array([0, 0, np.radians(4), 0]), 0.0, [], 0
    for ms in range(1000 * segundos):
        if ms % 4 == 0:
            novo = float(np.clip(-K @ estado, -TETO, TETO))
            a_caminho.append((ms if espera else ms + demora_ms, novo))
        while a_caminho and a_caminho[0][0] <= ms:
            torque = a_caminho.pop(0)[1]
        estado = fino[:4, :4] @ estado + fino[:4, 4] * torque
        if abs(estado[2]) > np.radians(35):
            return f"cai em {ms / 1000:.1f} s"
    return f"em pé, a {abs(1000 * estado[0]):.1f} mm"

for demora in (0, 6, 12, 19, 30):
    print(f"placa responde em {demora:2} ms   simulador que espera: {ao_vivo(demora, True):18} em tempo real: {ao_vivo(demora, False)}")
```

```text
placa responde em  0 ms   simulador que espera: em pé, a 0.0 mm    em tempo real: em pé, a 0.0 mm
placa responde em  6 ms   simulador que espera: em pé, a 0.0 mm    em tempo real: em pé, a 0.0 mm
placa responde em 12 ms   simulador que espera: em pé, a 0.0 mm    em tempo real: em pé, a 2.7 mm
placa responde em 19 ms   simulador que espera: em pé, a 0.0 mm    em tempo real: em pé, a 3.7 mm
placa responde em 30 ms   simulador que espera: em pé, a 0.0 mm    em tempo real: cai em 0.3 s
```

![Inclinação do robô em tempo real para três demoras da placa](/midia/r180-placa-atraso.png)

_Em tempo real, a demora vira balanço, e depois tombo. Leonardo Araujo dos Santos, CC BY 4.0._

Cuidado com a linha dos 19 ms. O programa diz "em pé, a 3,7 mm", e a figura mostra o robô sacudindo 5° para cada lado, sem parar. "Não caiu" é uma nota muito generosa.

A coluna do meio é sempre perfeita, até com uma placa que cairia de cara no chão. **O simulador que espera não consegue reprovar uma placa lenta.** Ele nem é errado. Só responde outra pergunta:

| Pergunta | Simulador que espera | Tempo real |
| --- | --- | --- |
| a conta em C está certa? | responde, e sempre igual | responde, com sorte no meio |
| a placa é rápida o bastante? | **não responde** | responde |
| dá para depurar com calma? | dá | não: parou, caiu |

O do R180 espera, e por isso anota quanto tempo cada resposta levou. O robô em pé prova a conta. Quem prova o prazo é o cronômetro.

Veja as mensagens viajando, 20 vezes mais devagar:

<cena-3d nome="placa-no-laco"></cena-3d>

Repare numa coisa que o programa não mostrou. Em tempo real, não existe "manda de novo": quando a cópia chegasse, já seria notícia velha. Mensagem estragada vira torque velho, e com muitas delas o robô cai.

## O que a placa do R180 respondeu

Pela USB, com um ESP32 WROOM-32:

| Controlador | Conta, média | Conta, pior caso | Ciclo |
| --- | --- | --- | --- |
| LQR ou PID | 0,07 ms | | 4 ms |
| MPC | 0,7 ms | 2,6 ms | 4 ms |
| MPC não linear | 1,5 ms | 2,3 ms | 4 ms |
| rede com memória | 4,1 ms | 4,7 ms | 8 ms |

Antes de fatiar a memória, o MPC não linear chegava a **4,1 ms** e estourava o prazo por um fio. O robô simulado nem piscou, porque o simulador esperou. Foi a tabela que denunciou.

E o Wi-Fi? Com a rede daquela época, a espera foi de 19 ms em média, com um pior caso de **181**. Volte ao programa: com 30 já se cai. No robô real isso não importa, desde que a conta fique **dentro** da placa e o Wi-Fi leve só os pedidos de quem pilota.

### O culpado era o computador

De vez em quando a espera passava de 8 ms, e eu desconfiei da placa. Era injustiça. A resposta chegava na hora, mas o macOS levava uns 5 ms para **acordar** o simulador. Com o computador ocupado de propósito:

| Decisões com espera acima de 8 ms | Antes | Depois de pedir prioridade ao sistema |
| --- | --- | --- |
| rede | 213 em 1.000 | 0 |
| LQR | 117 em 1.000 | 0 |

Num HIL há dois computadores com prazo, e o seu notebook é o menos confiável deles.

## Estrague de propósito

A graça de um robô de mentira é poder quebrá-lo. O painel do R180 tem um botão que trava a IMU: ela repete o mesmo número para sempre.

![Painel no terminal com o aviso de motores desligados por falha de sensor](/midia/r180-placa-painel.png)

_A IMU travou, e a placa cortou os motores em 40 ms. Leonardo Araujo dos Santos, CC BY 4.0._

Vale testar assim, um por um: sensor travado, cabo arrancado no meio da rampa, placa reiniciada, mensagem repetida. As regras do corte estão em [quem desliga os motores](/rl/robo-realista/#quem-desliga-os-motores). E achar um erro aqui custa apertar "recomeçar".

O código inteiro, em C, com o painel e o parque de obstáculos, está em [`robotica-movel/r180/firmware`](https://github.com/vanedaltro/robotics_ros_mujoco_gazebo/tree/main/robotica-movel/r180/firmware).

## Onde isso falha

- **Os sensores não gastam tempo.** Ler a IMU de verdade por I2C ocupa a placa, e aqui a leitura chega pronta.
- **O pino não mexe.** Ninguém testou a ponte H, o PWM nem o ruído elétrico do motor.
- **O robô é o do simulador.** Se o modelo está errado, a placa acerta a conta errada.
- **Um cabo não é uma prova.** O robô cruzou os dez obstáculos do parque com a placa no comando, uma vez cada. Isso é demonstração. Para dizer que um controle é melhor, são [centenas de robôs](/rl/prova-final/).

## Mude e preveja

No segundo programa, tire a memória da placa: troque a condição `passo == self.ultimo + 1` por `True`, para ela pensar em toda mensagem. Com 20% de estrago, muda alguma coisa?

<details>

<summary>O que aparece</summary>

Nada. Tudo igual, até a quarta casa. Este LQR não guarda memória: o mesmo estado dá sempre o mesmo torque, e pensar duas vezes não muda a resposta.

Então o número do passo é frescura? Aqui, sim. Na placa do R180, não: ela soma velocidades para achar a posição, filtra e guarda o passado da rede. Pensar duas vezes no mesmo instante somaria duas vezes o mesmo pedaço de caminho.

</details>

## Treino rápido

1. A mensagem tem 100 bytes, com a moldura. Quanto leva a 921.600 bits por segundo?
2. O robô ficou em pé num simulador que espera. A placa cumpre o prazo?
3. Chegou o passo 41 duas vezes. O que a placa faz na segunda?
4. Chegou o 43 depois do 41. E agora?
5. A média da ida e volta é 7,3 ms, para um ciclo de 8. Está tudo certo?
6. Por que não mandar à placa a posição exata do simulador?

<details>
<summary>Respostas do treino</summary>

1. 1.000 bits, cerca de 1,1 ms
2. Não dá para saber só com isso. Olhe o tempo medido de cada resposta
3. Devolve a resposta guardada, sem pensar de novo
4. Responde com erro: um passo se perdeu, e a memória dela ficaria torta
5. Não dá para dizer. Na primeira versão do R180, uma em cada quatro passava de 8, e a média escondia
6. Porque o robô real não tem isso, e o teste esconderia erros da estimativa

</details>

## Exercícios

**1.** A serial roda a 115.200 bits por segundo. Quanto levam os 228 bytes do ciclo do R180? O que dá para fazer?

<details>
<summary>Resposta 1</summary>

2.280/115.200 = 19,8 ms, mais que dois ciclos de 8. Ou se aumenta a velocidade, ou se encolhe a mensagem. Trocar números de 4 bytes por inteiros de 2 corta quase metade e ainda não basta.

</details>

**2.** Num simulador que espera, a placa responde em 12 ms, e cada passo simula 8. Em quanto tempo de relógio roda um ensaio de 8 s?

<details>
<summary>Resposta 2</summary>

São 1.000 passos. Só de espera, 12 s, mais o tempo da simulação. O ensaio sai em câmera lenta, e certo.

</details>

**3.** Em tempo real, 10% das mensagens se perdem, e cada torque vale até o próximo chegar. Qual a chance de perder três seguidas? Com ciclo de 8 ms, quantas vezes por minuto isso acontece, mais ou menos?

<details>
<summary>Resposta 3</summary>

0,1³ = 0,001. São 125 decisões por segundo, 7.500 por minuto: umas 7 vezes por minuto o robô passa pelo menos 24 ms sem resposta nova. "Raro" some rápido quando se decide 125 vezes por segundo.

</details>

**4.** Desenhe um ensaio que reprove uma placa lenta **sem** fazer o simulador correr em tempo real.

<details>
<summary>Resposta 4</summary>

Meça a demora de cada resposta e aplique o torque com esse atraso no mundo simulado: se a placa levou 12 ms, o torque novo só vale 12 ms simulados depois. O simulador espera, e o robô paga pela demora. É o melhor dos dois mundos, e dá para repetir.

</details>

**Próximo:** [9.21 · CAN: a rede dos motores](/robo-real/can/)
