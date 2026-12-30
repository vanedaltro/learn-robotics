---
title: "9.7 · Motores, transmissões e baterias"
description: "Você manda o robô arrancar e o computador de bordo reinicia. Ninguém encostou nele. O motor puxou treze ampères por um instante, a tensão da bateria afundou e o…"
---

Você manda o robô arrancar e o computador de bordo reinicia. Ninguém encostou nele. O motor puxou treze ampères por um instante, a tensão da bateria afundou e o processador foi junto.

O controlador pede torque, mas a bateria só sabe oferecer tensão. No meio do caminho ficam fios, bobinas, ímãs e engrenagens, e cada um cobra pedágio. Quanto do pedido chega à roda?

**Antes de começar:** [motor de corrente contínua](/fisica/eletricidade-e-motor/) e [EDOs e constante de tempo](/fisica/equacoes-diferenciais/).

## A corrente de partida, no lápis

Um motor girando também é um gerador. Ele produz uma tensão contrária à que recebe, a **força contraeletromotriz** (f.c.e.m.), proporcional à rotação: $k_e\omega$. É ela que segura a corrente. Parado, não há f.c.e.m., e quem limita é só a resistência.

Use estes números:

| Símbolo | Significado | Valor |
|---|---|---|
| $V_0$ | tensão da bateria cheia, em aberto | 12,6 V |
| $R$ | resistência do enrolamento | 0,8 Ω |
| $R_b$ | resistência interna da bateria | 0,12 Ω |
| $L$ | indutância | 4 mH |
| $k$ | constante do motor ($k_t=k_e$) | 0,08 N·m/A |
| $b$ | atrito viscoso | 0,002 N·m·s/rad |
| $J$ | inércia do eixo | 0,002 kg·m² |

**Eixo travado:** $i=12{,}6/(0{,}8+0{,}12)\approx13{,}7$ A.

**Girando em regime:** o torque do motor empata com o atrito, $ki=b\omega$, então $i=0{,}025\,\omega$. Coloque isso na conta das tensões:

$$
12{,}6=0{,}92\,(0{,}025\,\omega)+0{,}08\,\omega=0{,}103\,\omega\quad\Rightarrow\quad\omega\approx122\ \text{rad/s},\quad i\approx3{,}1\ \text{A}
$$

A partida custa mais de quatro vezes a corrente do passeio. É por isso que o fio, o fusível e o driver são escolhidos pelo pior instante, não pela média.

## As equações do caminho

Some as tensões na volta do circuito e os torques no eixo:

$$
L\,\dot i=V-Ri-k_e\omega,\qquad J\,\dot\omega=k_t i-b\omega-\tau_L
$$

$\tau_L$ é o torque da carga. As duas equações se mordem: a corrente acelera o eixo, e o eixo girando freia a corrente.

Por que $k_t$ e $k_e$ são o mesmo número em unidades do SI? Multiplique a primeira equação por $i$ e a segunda por $\omega$ e some. A energia guardada é $\tfrac12Li^2+\tfrac12J\omega^2$, e ela muda assim:

$$
\frac{dE}{dt}=Vi-Ri^2-b\omega^2-\tau_L\omega+(k_t-k_e)\,i\,\omega
$$

O último termo seria energia surgindo do nada. Para a conta fechar, $k_t=k_e$. Isso também serve de teste: se a sua simulação esquenta um motor desligado, tem sinal trocado.

### Dois relógios

A corrente se ajusta em $L/(R+R_b)\approx4{,}3$ ms. O eixo, já contando o freio da f.c.e.m., leva

$$
\tau_m=\frac{J}{b+k^2/(R+R_b)}=\frac{0{,}002}{0{,}002+0{,}00696}\approx0{,}22\ \text{s}
$$

Cinquenta vezes mais devagar. É essa distância que permite controlar em **cascata**: uma malha rápida cuida da corrente, outra por fora cuida da velocidade, e a mais externa cuida da posição.

## Simulando a arrancada

A bateria perde tensão quando descarrega. Quem mede o quanto resta é o **SOC** (*state of charge*, estado de carga), de 0 a 1. Aqui usamos uma reta simples: tensão em aberto igual a $12+0{,}6\,\text{SOC}$. A capacidade é 2 Ah, ou 2 × 3.600 = 7.200 coulombs.

```python
import numpy as np
from scipy.integrate import solve_ivp

R = 0.8            # ohm, enrolamento
R_BATERIA = 0.12   # ohm, resistência interna
L = 0.004          # H
K_MOTOR = 0.08     # N·m/A e V·s/rad
B_ATRITO = 0.002   # N·m·s/rad
J = 0.002          # kg·m²
CAPACIDADE = 7200  # C (2 Ah)

def motor(t, estado):
    corrente, rotacao, carga = estado
    tensao = 12 + 0.6 * carga - R_BATERIA * corrente
    d_corrente = (tensao - R * corrente - K_MOTOR * rotacao) / L
    d_rotacao = (K_MOTOR * corrente - B_ATRITO * rotacao) / J
    d_carga = -corrente / CAPACIDADE
    return [d_corrente, d_rotacao, d_carga]

t = np.linspace(0, 1, 2001)
solucao = solve_ivp(motor, (0, 1), [0, 0, 1], t_eval=t, rtol=1e-8, atol=1e-10)
corrente, rotacao, carga = solucao.y
i = corrente.argmax()
pico, fim = corrente[i], corrente[-1]
print(f"pico: {pico:.2f} A aos {1000 * t[i]:.1f} ms")
print(f"no fim: {fim:.2f} A e {rotacao[-1]:.0f} rad/s")
print(f"tensão no terminal: {12.6 - R_BATERIA * pico:.2f} V no pico, {12.6 - R_BATERIA * fim:.2f} V no fim")
```

```
pico: 13.02 A aos 18.5 ms
no fim: 3.18 A e 121 rad/s
tensão no terminal: 11.04 V no pico, 12.22 V no fim
```

O pico ficou um pouco abaixo dos 13,7 A porque, em 18 ms, o eixo já começou a girar e a f.c.e.m. entrou em campo. E olha a tensão: 11,04 V. Uma bateria velha, com o triplo da resistência interna, afundaria bem mais. Achamos o culpado do computador reiniciando.

E dá para consertar sem trocar a bateria. Em vez de pedir tudo de uma vez, suba o comando aos poucos, em **rampa**. O eixo ganha rotação, a f.c.e.m. cresce, e a corrente nunca chega ao pico. Com a bateria velha, de 0,36 Ω, a tensão mínima passa de 8,8 V para 9,6 V com uma rampa de 200 ms.

<cena-3d nome="bateria-afunda"></cena-3d>

![À medida que a rotação sobe, a força contraeletromotriz limita a corrente.](/midia/p46.png)

[Vídeo 2D · A corrente de partida](/midia/p46.mp4) · código no bloco 46 de [Controle-46-60.zip](/midia/controle-46-60.zip), com a numeração de uma edição anterior.

**Experimento.** Triplique `R_BATERIA`. Preveja o novo pico com a conta do eixo travado e a tensão no terminal antes de rodar.

<details>

<summary>O que aconteceu aqui</summary>

Com o eixo travado, a conta dá $12{,}6/(0{,}8+0{,}36)=10{,}9$ A. O pico sai um pouco menor, 10,5 A, contra 13,0 A antes.

No terminal, a tensão cai a 8,8 V. Era 11,0 V. É aí que o computador ligado na mesma bateria reinicia.

</details>

## PWM: ligar e desligar muito rápido

O driver não produz 6 V a partir de 12. Ele liga e desliga a bateria milhares de vezes por segundo, e a indutância do motor alisa a corrente. Isso é o **PWM**. Com o interruptor ligado durante uma fração $D$ do tempo, o motor sente em média $D\,V$.

E a bateria entrega qual corrente? Pela potência, sem perdas: $V i_{bat}=(DV)\,i_{motor}$, logo $i_{bat}=D\,i_{motor}$. Com metade do ciclo e 10 A no motor, saem 5 A da bateria. O fio do motor esquenta mais que o da bateria, e isso não é defeito.

## Engrenagem: troca velocidade por força

Uma redução $N=\omega_{motor}/\omega_{roda}$ divide a velocidade por $N$ e, no caso ideal, multiplica o torque por $N$.

E quanto pesa a roda vista do motor? A energia de giro tem de ser a mesma dos dois lados:

$$
\tfrac12J_c\,\omega_{roda}^2=\tfrac12J_c\left(\frac{\omega_{motor}}{N}\right)^2=\tfrac12\left(\frac{J_c}{N^2}\right)\omega_{motor}^2
$$

A inércia da carga chega ao motor dividida por $N^2$. Com redução de 10, uma roda de 0,05 kg·m² parece ter só 0,0005.

O preço vem no sentido contrário: a inércia do motor, vista da roda, é **multiplicada** por $N^2$. Robô com redução alta fica duro quando leva um empurrão. É por isso que pernas dinâmicas costumam usar redução baixa.

Engrenagem de verdade também tem folga e torce. A torção $\delta=\theta_{motor}/N-\theta_{roda}$ age como uma mola com amortecedor no meio da transmissão, com torque $k_s\delta+b_s\dot\delta$, em que $k_s$ é a dureza da transmissão e $b_s$ o amortecimento dela. Se o controlador for rápido demais, ele começa a conversar com essa mola em vez de conversar com a roda.

## Pico ou contínuo? O motor também cansa

Você consegue subir um lance de escada correndo. Vinte andares, não. O motor é igual: aguenta um torque alto por instantes e um bem menor o dia inteiro. No catálogo, são o **torque de pico** e o **torque contínuo**.

Quem separa os dois é o calor. O enrolamento esquenta com $Ri^2$. Como o torque é proporcional à corrente, o calor cresce com o **quadrado** do torque: dobrou o torque, quadruplicou o calor. E o cobre esfria devagar, com uma constante de tempo $T$.

Chame de $q$ o quanto do orçamento de calor já foi gasto: 0 é motor frio, 1 é o limite. Com torque $\tau$ e torque contínuo $\tau_c$:

$$
\dot q=\frac{(\tau/\tau_c)^2-q}{T}
$$

Confira os extremos. No torque contínuo, $q$ vai para 1 e para lá, exatamente no limite. Acima dele, passaria de 1.

**Na mão.** No R180, uso pico de 35 mN·m, contínuo de 21 e $T=4$ s. A 35, $(35/21)^2=2{,}78$. Do frio, $q=2{,}78\,(1-e^{-t/4})$, e chega a 1 quando $t=-4\ln(1-1/2{,}78)\approx1{,}8$ s. É esse o fôlego: menos de dois segundos.

O programa da placa faz essa conta a cada ciclo e vai baixando o limite antes de chegar em 1:

```python
PICO, CONTINUO, T_CALOR = 0.035, 0.021, 4.0      # N·m, N·m, s

def limite(calor):
    """Pico inteiro até 80% do calor. Dali desce em linha reta até o contínuo."""
    folga = np.clip((1 - calor) / 0.2, 0, 1)
    return CONTINUO + (PICO - CONTINUO) * folga

def esforco(pedido, segundos, h=0.004):
    calor, historia = 0.0, []
    for k in range(round(segundos / h)):
        torque = min(pedido(k * h), limite(calor))
        calor += h * ((torque / CONTINUO) ** 2 - calor) / T_CALOR
        historia.append((torque, calor))
    return np.array(historia)

sempre = esforco(lambda t: 0.035, 10)
trancos = esforco(lambda t: 0.035 if t % 1 < 0.2 else 0.005, 10)   # 0,2 s de força a cada segundo
for nome, h in (("35 mN·m sem parar", sempre), ("trancos de 0,2 s", trancos)):
    print(f"{nome:18} maior calor {h[:, 1].max():.2f}   torque eficaz {1000 * np.sqrt(np.mean(h[:, 0]**2)):.1f} mN·m   teto no fim {1000 * limite(h[-1, 1]):.0f} mN·m")
```

```
35 mN·m sem parar  maior calor 1.00   torque eficaz 24.1 mN·m   teto no fim 21 mN·m
trancos de 0,2 s   maior calor 0.60   torque eficaz 16.3 mN·m   teto no fim 35 mN·m
```

Quem pede força sem parar acaba no torque contínuo. Quem pede em trancos curtos quase não esquenta e tem o pico sempre à mão. Um robô que se equilibra é do segundo tipo, e por isso o pico vale tanto: quando cortei o R180 em 25 mN·m, a rede que treinou com 35 foi de 2 para 18 quedas em 60 rampas, e de 6 para 24 em 60 lombadas. Tudo na simulação.

Para escolher um motor, olhe os dois números. O maior torque do ensaio tem de caber no pico. E o **torque eficaz**, a raiz da média dos quadrados, tem de caber no contínuo.

:::caution

Os 35, os 21 e os 4 s do R180 são hipóteses minhas, tiradas da regra do fabricante de usar até um quarto do torque travado. Meça no seu motor antes de confiar.

:::

## O motor de três fios

Esta parte é um resumo, para você reconhecer os nomes no manual do driver. Os [dois](/robo-real/motor-brushless/) [próximos](/robo-real/foc/) capítulos explicam cada um com calma.

Motores sem escovas não têm um par de terminais, têm três fases, e quem faz a troca das bobinas é a eletrônica. No **BLDC** clássico, a troca é em seis passos. No controle senoidal, chamado **FOC**, as três correntes são descritas num referencial que gira junto com o ímã. Essa mudança de eixos é a **transformação de Park**.

Sobram duas correntes: $i_d$, alinhada com o ímã, e $i_q$, a 90° dele. Com $p$ pares de polos, fluxo do ímã $\lambda_m$ e velocidade elétrica $\omega_e=p\,\omega$:

$$
\begin{aligned}
v_d&=Ri_d+L_d\dot i_d-\omega_eL_qi_q\\
v_q&=Ri_q+L_q\dot i_q+\omega_e(L_di_d+\lambda_m)\\
\tau&=\tfrac32\,p\,\big[\lambda_mi_q+(L_d-L_q)i_di_q\big]
\end{aligned}
$$

Os termos com $\omega_e$ aparecem porque os eixos giram. Se $L_d=L_q$ e você mantém $i_d=0$, resta $\tau=\tfrac32p\lambda_mi_q$: torque proporcional a uma corrente só, igual ao motor de escovas. Todo o trabalho foi para voltar ao caso fácil.

## Onde isso falha

O modelo elétrico ignora que a resistência do cobre sobe perto de 0,4% por grau, e o de calor trata o motor inteiro como uma peça só, quando o cobre esquenta muito antes da carcaça. Ele também não vê a ondulação do PWM. E a reta da bateria só serve para um ensaio curto: a curva real despenca no fim da carga.

## Treino rápido

1. Bateria de 12 V, 1 Ω no enrolamento e 0,2 Ω na bateria. Qual a corrente com o eixo travado?
2. Nesse instante, quanto sobra de tensão no terminal?
3. O motor puxa 8 A com ciclo ativo de 25%. Quanto sai da bateria?
4. Uma roda de 0,05 kg·m² com redução de 5. Que inércia o motor sente?
5. O motor do capítulo gira a 100 rad/s. Qual a f.c.e.m.?

<details>

<summary>Respostas do treino</summary>

1. 12/1,2 = 10 A.
2. 12 − 0,2 × 10 = 10 V.
3. 0,25 × 8 = 2 A.
4. 0,05/25 = 0,002 kg·m².
5. 0,08 × 100 = 8 V.

</details>

## Exercícios

**1.** Calcule a corrente de eixo travado com uma bateria de resistência interna 0,36 Ω.

<details>

<summary>Resposta 1</summary>

12,6/(0,8 + 0,36) ≈ 10,9 A. A tensão no terminal cai para 12,6 − 0,36 × 10,9 ≈ 8,7 V.

</details>

**2.** Uma roda com 0,08 kg·m² está ligada por redução de 20. Que inércia o motor sente?

<details>

<summary>Resposta 2</summary>

0,08/400 = 0,0002 kg·m². Dez vezes menos que a inércia do próprio eixo do exemplo.

</details>

**3.** Quanto tempo uma bateria de 2 Ah alimenta 3,2 A, no cálculo ideal?

<details>

<summary>Resposta 3</summary>

7.200/3,2 = 2.250 s, cerca de 37 minutos. Na prática pare antes: a tensão cai e a bateria sofre no fim da descarga.

</details>

**4.** Um motor sem escovas tem p = 7, fluxo de 0,005 V·s e recebe 10 A em q. Qual o torque, com $i_d=0$?

<details>

<summary>Resposta 4</summary>

1,5 × 7 × 0,005 × 10 = 0,525 N·m.

</details>

**Próximo:** [9.8 · Motor brushless: três fios e nenhuma escova](/robo-real/motor-brushless/)
