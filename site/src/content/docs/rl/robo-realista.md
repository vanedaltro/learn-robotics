---
title: "8.17 · R180 · O robô que não obedece"
description: "A rede ganhava do LQR em quase tudo. Aí troquei uma linha do simulador: o motor passou a receber tensão, como o de verdade. Em 100 robôs, a rede derrubou 98…"
---

A rede ganhava do LQR em quase tudo. Aí troquei uma linha do simulador: o motor passou a receber **tensão**, como o de verdade. Em 100 robôs na rampa, a rede derrubou 98. O LQR, os 100. Ninguém mexeu na rede, nem na rampa. O que aconteceu?

O simulador era educado demais. Você pedia torque e recebia torque, na hora e na medida. Este capítulo ensina o robô simulado a desobedecer como um robô real. Os tamanhos dos defeitos são hipóteses: nada foi medido no R180, que ainda não está montado.

**Antes de começar:** [Eletricidade e motor](/fisica/eletricidade-e-motor/), [Amostragem e atraso](/controle/amostragem-e-atraso/), [Da simulação ao robô: sorteio de domínio](/rl/sim-to-real/) e [R180 · O acelerômetro e o professor](/rl/acelerometro-e-professor/).

## Estrague uma coisa por vez

Peguei a melhor rede da época e o LQR, sem treinar nem ajustar de novo, e pus **um defeito por vez** no robô simulado. São 100 robôs por casa:

| Quedas em 100 | LQR, plano | Rede, plano | LQR, rampa 15° | Rede, rampa 15° |
| --- | --- | --- | --- | --- |
| como no treino | 0 | 0 | 10 | 10 |
| encoder com 617 contagens por volta | 0 | 0 | 10 | 10 |
| uma roda 10% mais forte, a outra 10% mais fraca | 0 | 0 | 11 | 14 |
| atraso de 20 ms | 7 | 1 | 27 | 21 |
| atraso de 28 ms | 47 | 32 | 74 | 81 |
| atrito seco de 2 mN·m por roda | 0 | 0 | 42 | 19 |
| atrito seco de 5 mN·m por roda | 4 | 0 | 93 | 72 |
| motor recebe tensão, e ninguém compensa | **100** | **83** | **100** | **98** |

Repare no que **não** importou: o encoder grosseiro e as rodas desiguais. Daria para gastar uma semana neles. Estragar uma coisa por vez diz onde vale a pena trabalhar.

## Por que a tensão derruba todo mundo?

Porque o motor que gira também é um gerador, e gera contra você. É a [força contraeletromotriz](/fisica/eletricidade-e-motor/). Para o motor do R180, cada rad/s rouba 1,365 mN·m:

$$
\tau=\underbrace{k\,V}_{\text{o que você pediu}}-\underbrace{b_e\,\omega}_{\text{o que o giro tira}}
$$

**Na mão.** O robô anda a 0,25 m/s. A roda tem 3 cm de raio, então gira a $0{,}25/0{,}03=8{,}3$ rad/s. O motor perde $8{,}3\times1{,}365=11{,}4$ mN·m em cada roda. O pico que ele aguenta é 35. **Um terço da força sumiu**, e o controle não sabe.

O remédio é o firmware pedir a mais, exatamente o que vai sumir. Ele lê a velocidade no encoder e soma $b_e\,\omega$ ao pedido antes de virar tensão.

Vamos conferir num robô menor, que cabe na página: só a inclinação e a posição, com um LQR que enxerga tudo sem ruído. Ele leva 200 robôs inclinados 1 m à frente:

```python
import numpy as np
from scipy.linalg import expm, solve_discrete_are

m, M, r, l, I, g = 0.29332, 0.02268, 0.03, 0.081759, 4.70073e-4, 9.81   # o R180 do capítulo 7.3
FREIO = 0.001365                               # N·m por rad/s: o que o motor perde ao girar
PICO, TRAVADO = 0.035, 0.0843                  # N·m por roda
D = np.array([[m + 1.5 * M, m * l], [m * l, I + m * l**2]])
T = 0.004                                      # s entre decisões

bloco = np.zeros((5, 5))
bloco[0, 1] = bloco[2, 3] = 1
bloco[[1, 3], :4] = np.linalg.solve(D, [[0, 0, 0, 0], [0, 0, m * g * l, 0]])
bloco[[1, 3], 4] = np.linalg.solve(D, [2 / r, -2])
exato = expm(bloco * T)
A, B = exato[:4, :4], exato[:4, [4]]
Q, R = np.diag(1 / np.square([0.10, 0.20, np.radians(3), 1.0])), np.array([[1 / 0.0125**2]])
P = solve_discrete_are(A, B, Q, R)
K = np.linalg.solve(R + B.T @ P @ B, B.T @ P @ A)[0]

def testar(tensao=False, compensa=False, atrito=0.0, atraso=0, bateria=1.0, robos=200, segundos=6):
    """Solta robôs inclinados e leva todos 1 m à frente. Devolve quedas e o quanto balançam no fim."""
    rng = np.random.default_rng(0)
    x, v, phi, w = np.zeros((4, robos))
    phi += np.radians(rng.uniform(-3, 3, robos))
    fila = [np.zeros(robos)] * atraso           # comandos a caminho, um a cada 4 ms
    em_pe, fim, h = np.ones(robos, bool), [], 0.001
    for k in range(round(segundos / h)):
        giro = v / r - w                        # velocidade da roda vista pelo motor
        if k % 4 == 0:
            alvo = min(0.25 * k * h, 1.0)       # anda a 0,25 m/s até 1 m
            fila.append(np.clip(-(np.array([x - alvo, v - 0.25 * (alvo < 1), phi, w]).T @ K), -PICO, PICO))
            pedido = fila.pop(0)
            soma = FREIO * giro if compensa else 0.0
        torque = bateria * np.clip(pedido + soma, -TRAVADO, TRAVADO) - (FREIO * giro if tensao else 0.0)
        acel = np.linalg.solve(D, np.array([2 * torque / r, m * g * l * np.sin(phi) - 2 * torque]))
        # atrito seco: segura até o limite, e nunca empurra a roda para trás
        por_torque = np.linalg.solve(D, [2 / r, -2.0])
        ganho = por_torque[0] / r - por_torque[1]
        seco = np.clip(-(giro + h * (acel[0] / r - acel[1])) / (h * ganho), -atrito, atrito)
        v, w = v + h * (acel[0] + por_torque[0] * seco), w + h * (acel[1] + por_torque[1] * seco)
        x, phi = x + h * v, phi + h * w
        em_pe &= np.abs(phi) < np.radians(35)
        x, v, phi, w = (np.where(em_pe, q, 0) for q in (x, v, phi, w))
        if k * h > segundos - 1.5:
            fim.append(1000 * (x[em_pe] - 1))
    fim = np.array(fim)
    return robos - em_pe.sum(), np.ptp(fim, axis=0).mean() if em_pe.any() else np.nan

casos = {
    "pede torque, recebe torque": {},
    "pede torque, recebe tensão": dict(tensao=True),
    "tensão, com a conta do firmware": dict(tensao=True, compensa=True),
    "atraso de 12 ms": dict(atraso=3),
    "atraso de 20 ms": dict(atraso=5),
    "atraso de 28 ms": dict(atraso=7),
    "atrito seco de 2 mN·m": dict(atrito=0.002),
    "bateria a 80%": dict(tensao=True, compensa=True, bateria=0.8),
    "tudo junto, com 12 ms": dict(tensao=True, compensa=True, atrito=0.002, atraso=3, bateria=0.9),
}
for nome, defeito in casos.items():
  quedas, balanco = testar(**defeito)
  resto = f"balança {balanco:4.0f} mm no lugar" if quedas < 200 else ""
  print(f"{nome:33} {quedas:3} quedas em 200   {resto}")
```

```text
pede torque, recebe torque          0 quedas em 200   balança   57 mm no lugar
pede torque, recebe tensão          0 quedas em 200   balança  223 mm no lugar
tensão, com a conta do firmware     0 quedas em 200   balança   57 mm no lugar
atraso de 12 ms                     0 quedas em 200   balança   60 mm no lugar
atraso de 20 ms                     0 quedas em 200   balança   69 mm no lugar
atraso de 28 ms                   200 quedas em 200   
atrito seco de 2 mN·m               0 quedas em 200   balança   92 mm no lugar
bateria a 80%                       0 quedas em 200   balança   91 mm no lugar
tudo junto, com 12 ms               0 quedas em 200   balança  111 mm no lugar
```

![Posição de um robô com três motores: só com a conta do firmware a tensão se comporta como torque](/midia/r180-tensao-e-torque.png)

_Um dos robôs do programa. A linha tracejada cobre a cinza. Leonardo Araujo dos Santos, CC BY 4.0._

A última coluna é quanto o robô ainda passeia no último 1,5 s. Com tensão e sem compensar, ele não cai, mas passa do ponto e volta: 22 cm de passeio. No MuJoCo, com ruído, massa sorteada e atraso, esse passeio vira tombo. Com a conta do firmware, volta aos mesmos 57 mm do motor ideal.

O atraso tem outro jeito de matar: não avisa. Com 20 ms, quase nada muda. Com 28, caem todos. E a bateria fraca não é inofensiva: a conta do firmware supõe os volts cheios, e parte dela some.

Teste você. A bandeira muda de lugar de 4 em 4 segundos:

<cena-3d nome="motor-que-nao-obedece"></cena-3d>

## Até a compensação pode ser malfeita

A mesma conta, feita de jeitos diferentes, nos mesmos 100 robôs:

| Quedas em 100 na rampa de 15° | LQR | Rede |
| --- | --- | --- |
| torque perfeito, como no treino | 10 | 10 |
| velocidade do encoder, sem filtro | 11 | 13 |
| encoder com filtro de 10 ms | 20 | 18 |
| compensação atrasada junto com o comando | 19 | 16 |
| bateria fraca, sem o firmware saber | 30 | 15 |
| atrito seco de 2 mN·m por roda | 47 | 20 |
| o mesmo atrito, compensado | 33 | 9 |

Daí sai a receita do firmware:

1. Some o que o giro tira, com a leitura **mais nova** do encoder, na hora de aplicar a tensão.
2. Não filtre essa velocidade. Ela dá saltos feios, e mesmo assim o atraso do filtro derruba mais.
3. Meça a bateria e corrija por ela.
4. Some o atrito seco que você mediu.

## O simulador também mente

Achei que tinha posto atrito seco no MuJoCo. A roda recebia um torque menor que o atrito e, em vez de ficar parada, girava devagarinho. Isso não é atrito seco. É mel.

Simulador gosta de contas suaves, e atrito seco é um degrau: ele prende **tudo** até o limite, e só depois solta. No ajuste padrão, o degrau vira uma rampa, e na rampa só há força se houver velocidade. Veja os dois:

```python
import numpy as np

INERCIA, SECO = 4e-5, 0.002                      # kg·m² na roda, N·m de atrito seco
h = 0.001

def girar(torque, atrito):
    """Força uma roda parada por 2 s. Devolve a velocidade final, em rad/s."""
    w = 0.0
    for _ in range(2000):
        livre = w + h * torque / INERCIA         # sem atrito, chegaria aqui
        if atrito == "suave":                    # cresce com a velocidade, até o limite
            w = livre - h * SECO * np.tanh(w / 1.0) / INERCIA
        else:                                    # segura tudo o que puder segurar
            w = livre - np.clip(livre, -h * SECO / INERCIA, h * SECO / INERCIA)
    return w

for torque in (0.0010, 0.0018, 0.0025):
    print(f"torque de {1000 * torque:.1f} mN·m: atrito suave {girar(torque, 'suave'):6.2f} rad/s   atrito que prende {girar(torque, 'prende'):6.2f} rad/s")
```

```text
torque de 1.0 mN·m: atrito suave   0.55 rad/s   atrito que prende   0.00 rad/s
torque de 1.8 mN·m: atrito suave   1.47 rad/s   atrito que prende   0.00 rad/s
torque de 2.5 mN·m: atrito suave  26.03 rad/s   atrito que prende  25.00 rad/s
```

Com 1,8 mN·m contra 2 de atrito, a roda de verdade não sai do lugar. A suave gira a 1,5 rad/s, ou 4,4 cm/s de robô. Para quem se equilibra corrigindo milímetros, é outro mundo. A tabela lá de cima foi feita com o atrito de mel, então as linhas de atrito estão **otimistas**.

O conserto foi endurecer o ajuste do atrito (`solref` e `solimp`, em `sim/real_env.py`) e só então confiar. A lição: teste o simulador num caso que você sabe responder sem ele. Roda parada com pouco torque fica parada.

## Tudo junto, em cada robô

Consertado o simulador, cada robô sorteado passou a trazer o pacote completo:

| Defeito | Sorteio |
| --- | --- |
| atrito seco por roda | 0 a 4 mN·m |
| quanto dele o firmware conhece | 40 a 110% |
| erro da medida da bateria | ±6% |
| tensão perdida na força máxima | 0 a 10% |
| diferença entre as rodas | cada uma ±10%, em sentidos opostos |
| atraso extra | 0, 4 ou 8 ms |
| pico e contínuo do motor | 35 e 21 mN·m, com [limite por calor](/robo-real/motores-e-baterias/#pico-ou-contínuo-o-motor-também-cansa) |

Dois cuidados de quem já errou nisso. O defeito sai do **próprio robô**: o robô 4.317 tem sempre o mesmo atrito, seja quem for o controle, e a comparação continua justa. E os clássicos foram **reajustados** no robô novo. Treinar a rede no difícil e deixar o LQR com o ajuste do fácil é ganhar no tapetão.

Foi nesse robô que o resto da história aconteceu. E começou mal: o professor caía mais que o LQR.

## Quem desliga os motores?

Não a rede. Ela sempre tem uma resposta, até para um sensor quebrado. Por isso o programa do ESP32 confere cada leitura **antes** de mostrá-la ao controle, seja rede, LQR ou PID:

| Motivo do corte | Quando |
| --- | --- |
| tombou | mais de 30° de inclinação ou de rolagem |
| sensor | leitura impossível, roda que salta mais de 2 rad em 4 ms, ou IMU repetindo o mesmo número por 32 ms |
| atraso | meio segundo sem mensagem, ou três decisões seguidas acima de 8 ms |

De onde saiu o 30°? De olhar quem sobrevive. Em 320 travessias difíceis, 260 terminaram em pé, e nenhuma delas passou de 28,4°. Nesses ensaios, quem passou disso caiu.

Com o robô no simulador e o controle na placa de verdade, travei a IMU de propósito: os motores desligaram em 40 ms. Repare no que ele **não** vê: um encoder parado, porque segurar o robô na rampa também é fazer força com a roda parada. E ele ainda não corta fio nenhum: falta ligar o pino da ponte H. O [9.14](/robo-real/microcontrolador/) mostra como se faz.

## Onde isso falha

Estes são os defeitos em que pensei. Faltam a folga do redutor, a vibração do motor na IMU, a deriva do rumo e o pneu macio. E as faixas do sorteio são palpites: se o atrito de verdade for 8 mN·m, o treino inteiro olhou para o lugar errado. Por isso, no robô real, a primeira tarefa é [medir](/robo-real/identificar-e-validar/), e não rodar a rede.

## Mude e preveja

No primeiro programa, use `tensao=True, compensa=True, bateria=1.2`: bateria mais cheia do que o firmware pensa. O robô compensa demais. Ele melhora ou piora em relação aos 57 mm? Rode.

<details>

<summary>O que aparece</summary>

Neste robô ele melhora: 38 mm. A bateria mais cheia aumenta todo torque em 20%, e o LQR tem folga de sobra para um ganho maior. Não conte com essa sorte: com atraso, a mesma folga vai embora, e compensar demais é empurrar a roda no sentido em que ela já gira.

</details>

## Treino rápido

1. A roda gira a 10 rad/s e o motor perde 1,365 mN·m por rad/s. Quanto some?
2. O pedido é de 1,5 mN·m e o atrito seco é de 2. A que velocidade a roda gira?
3. Por que não filtrar a velocidade usada na compensação?
4. Só a rede foi treinada com os defeitos novos. O que falta para comparar com o LQR?
5. A IMU trava e repete o mesmo número. Quem deve perceber, a rede ou o programa em volta dela?

<details>
<summary>Respostas do treino</summary>

1. 13,65 mN·m
2. Zero. Ela nem sai do lugar
3. Porque o atraso do filtro derruba mais que os saltos do encoder
4. Reajustar o LQR no mesmo robô com defeitos
5. O programa em volta. Para a rede, um número parado é só mais uma entrada

</details>

## Exercícios

**1.** O robô anda a 0,40 m/s com roda de 3 cm. Quanto do pico de 35 mN·m sobra por roda, sem compensação?

<details>
<summary>Resposta 1</summary>

A roda gira a 0,40/0,03 = 13,3 rad/s e perde 13,3 × 1,365 = 18,2 mN·m. Sobram 16,8, menos da metade.

</details>

**2.** A bateria está a 90% e o firmware não sabe. Ele pede 20 mN·m, com a roda a 8,3 rad/s, e compensa. Quanto chega?

<details>
<summary>Resposta 2</summary>

O firmware manda tensão para 20 + 11,4 = 31,4 mN·m. Chegam 90% disso, 28,3, e o giro tira 11,4. Sobram 16,9 mN·m. A perda de 10% na bateria virou 16% no torque.

</details>

**3.** Um colega diz que a rede é melhor porque caiu 19 vezes com atrito seco, contra 42 do LQR. O que você responde?

<details>
<summary>Resposta 3</summary>

Que nenhum dos dois foi preparado para o atrito, então a tabela mostra tolerância, e não quem é melhor. Para comparar, os dois precisam ser treinados ou ajustados com ele. E as quedas saíram com o atrito suave do simulador.

</details>

**4.** Como você testaria, em um minuto, se o atrito do seu simulador prende mesmo?

<details>
<summary>Resposta 4</summary>

Ponha o robô suspenso, aplique metade do torque de atrito e espere alguns segundos. A posição da roda não pode mudar. Outro jeito: um bloco numa rampa mais suave que o ângulo de atrito precisa ficar parado para sempre.

</details>

**Próximo:** [8.18 · R180 · O professor também erra](/rl/professor-que-erra/)
