# Controlador do ESP32

Recebe as leituras dos sensores e devolve o torque de cada roda e o ângulo de cada servo. Quem decide é a rede, o LQR, o PID, o MPC ou o NMPC, e dá para trocar com o robô andando. **Nenhum pino é acionado além da serial**: os comandos voltam para o simulador.

Para instalar e usar, veja o [README de cima](../README.md).

## Os arquivos

Comece por `sessao.c`: ele mostra o ciclo inteiro em poucas linhas.

| Arquivo | Responsabilidade | Depende do ESP32? |
|---|---|---|
| `controle.c` | velocidade, posição, histórico, as 296 entradas e os comandos. Vale para todos os controladores | não |
| `classicos.c` | o LQR, o PID e o que os dois MPCs pedem | não |
| `mpc.c` | o MPC linear: monta a conta do plano com matrizes prontas | não |
| `nmpc.c` | o MPC não linear: o pêndulo, o atraso, a força estimada e a conta do plano | não |
| `busca.c` | os melhores 15 torques dentro do limite do motor, para os dois MPCs | não |
| `seguranca.c` | quando desligar os motores. Não conhece o controlador | não |
| `memoria.c` | os 64 números que a rede guarda sobre o ensaio inteiro, uma GRU quantizada | não |
| `rede.c` | a rede quantizada | não |
| `protocolo.c` | quadros, CRC e formato das mensagens | não |
| `sessao.c` | junta tudo: uma mensagem entra, o controlador escolhido decide, uma resposta sai | não |
| `inteiros.h` | a multiplicação de pesos de 8 bits por sinais de 16, que a rede e a memória usam | não; usa a instrução MAC16 se ela existir |
| `conta.h` | as funções `limita` e `produto` | não |
| `ligacao_usb.c` | a serial da USB | sim |
| `ligacao_wifi.c` | Wi-Fi e UDP | sim |
| `main.c` | copia os pesos para a RAM e liga as tarefas | sim |
| `../computador.c` | o mesmo controlador como biblioteca do computador, para os testes | não |

`rede_dados.h`, `memoria_dados.h`, `controle_dados.h`, `classicos_dados.h`, `mpc_dados.h` e `nmpc_dados.h` são gerados por `python -m sim.export_c`, a partir da rede treinada, das medidas do simulador, dos ganhos usados nas provas e dos modelos do robô. Não edite: mude o Python e gere de novo.

## O que acontece em cada decisão

1. **`controle_sente`**, duas vezes, uma a cada 4 ms. Soma o acelerômetro e corrige com as rodas. A roda que patina é ignorada por um tempo.
2. **`controle_pede`**. Recebe onde o robô deve estar, acumula o erro e guarda a leitura no histórico.
3. **`controle_entrada`**. Monta os 296 números: três leituras inteiras, o erro acumulado, 256 ms de passado fino, 0,96 s de passado grosso e os próximos 120 ms do pedido.
4. **`memoria_anda`**. A cada quatro decisões, ou 32 ms, mistura o que ela lembra com essas entradas. A conta é dividida: metade da primeira camada, a outra metade, a mistura e o preparo da volta seguinte. Assim nenhuma decisão fica lenta, e o resumo novo sai 16 ms depois da leitura. O resumo, de 64 números, entra na rede junto com as 296.
5. **`rede_inteira`**. Escolhe quatro ações de -1 a 1: torque comum, giro, pernas juntas e pernas opostas.
6. **`controle_atua`**, duas vezes. Transforma as ações em torque e em ângulo dos servos, com os limites de torque e de velocidade.

## Desligamento de segurança

`seguranca.c` confere cada leitura **antes** do controlador e vale igual para todos os controladores. Ao cortar, as rodas ficam sem força e os servos param onde estavam.

| Motivo | Quando |
|---|---|
| `tombou` | mais de 30° de inclinação ou de rolagem |
| `sensor` | número inválido, valor fora da escala da IMU, roda que salta mais de 2 rad em 4 ms, ou IMU repetindo a mesma leitura por 32 ms |
| `atraso` | meio segundo sem mensagem, ou três decisões seguidas acima de 8 ms |

- **Não religa sozinho.** O primeiro motivo fica guardado até um novo `INICIO`. Um robô caído nem começa.
- **Uma leitura ruim não chega ao controlador**, para não estragar a memória dele.
- **A vigia roda separada**, a cada 10 ms, em `main.c`. Se o cabo sair ou uma decisão travar, ela corta mesmo sem mensagem.
- **De onde vêm os 30°:** em 320 travessias difíceis, 260 terminaram em pé, e nenhuma delas passou de 22,8° de inclinação ou 28,4° de rolagem.

No ESP32 de verdade, por USB, os quatro tipos de leitura ruim, a IMU travada e o silêncio desligaram a rede, o LQR e o PID. A IMU travada levou 40 ms. Um ensaio normal de 900 decisões passou sem corte.

**O que ela não percebe:** um encoder parado, porque segurar o robô na rampa também exige força com a roda parada; e uma IMU que erra devagar.

## Os pesos em 8 bits

- **Um passo por neurônio.** Cada neurônio tem um número real que diz quanto vale uma unidade da sua soma. A soma é em inteiros, e só o resultado vira ponto flutuante.
- **Os desvios compensam o erro médio** do arredondamento, medido em robôs simulados já gastos.
- **Onde ficam.** Na flash, ler os pesos demoraria demais. Os da rede, 156 kB, vão para a RAM comum. Os da memória, 43 kB, vão para a sobra da memória de instruções, que só entrega 4 bytes por vez. Por isso `soma_inteira` lê os pesos de quatro em quatro.
- **O Wi-Fi ficou com poucos reservatórios**, em `sdkconfig.defaults`: com os padrões, a memória da placa acabava ao ligá-lo. Sobram 47 kB com tudo ligado, e a placa mostra esse número na serial ao ligar.

Se mudar `sdkconfig.defaults`, apague o `sdkconfig.esp32dev`, que o PlatformIO gera e não atualiza sozinho.

## Os clássicos

`sessao.c` troca o passo 5 por uma chamada de `classicos.c`. O resto é igual, e a memória também anda: assim a rede assume no meio do ensaio já conhecendo o robô. Isso custa cerca de 0,5 ms por decisão, também com um clássico no comando.

- **LQR:** quatro ganhos, sobre posição, velocidade, inclinação e giro, que mudam com o comprimento da perna. Soma um termo do erro acumulado.
- **PID:** a posição pede velocidade, a velocidade pede inclinação e a inclinação pede torque. O laço de velocidade anda a cada 20 ms.
- **MPC:** a cada 8 ms, planeja os torques dos próximos 120 ms e usa só o primeiro. Também soma um termo do erro acumulado, a cada 4 ms.
- **NMPC:** o MPC não linear. Planeja no mesmo ritmo, e conta com o atraso e com a força da rampa.
- **Rumo e pernas** são iguais em todos: um PD para o rumo, e o servo no ângulo do comprimento pedido.

Eles decidem a cada 4 ms, com uma leitura nova. Por isso há uma mensagem a mais no meio de cada passo de 8 ms:

```
rede       PASSO ─ decide 4 + 4 ms ───────────── PASSO
clássicos  PASSO ─ decide 4 ms ─ MEIO ─ decide 4 ms ─ PASSO
```

Na troca, quem assume começa sem erro acumulado. A estimativa e o histórico continuam, e a memória da rede segue ouvindo os sensores enquanto um clássico dirige. Só um novo `INICIO` a apaga.

### O MPC por dentro

O LQR calcula o torque de agora. O MPC pergunta: *que 15 torques, um a cada 8 ms, seguem melhor o pedido sem passar do limite do motor?* Os ajustes são os das provas (`imu mpc+soma`).

1. **O modelo:** estado seguinte = A · estado + B · torque, com posição, velocidade, inclinação e giro.
2. **O custo** soma erro e esforço dos 15 passos e vira uma conta só, ½ uᵀHu + fᵀu. A matriz H não muda e vem pronta de `sim/export_c.py`. A cada plano só se calcula f, com o estado e o pedido de agora.
3. **Sem limite no caminho,** a resposta é uma multiplicação: u = −H⁻¹f. É o que acontece quase sempre.
4. **Com torque no limite,** `busca.c` prende nele os torques que passariam, melhora os outros e repete, até nada mais ganhar com a troca. É o método do conjunto ativo. Ela para em 25 voltas, para o tempo nunca passar do previsto. O plano respeita o limite do motor em qualquer volta.

O pedido chega à placa em quatro instantes à frente. Entre eles, a velocidade vai em linha reta.

### O NMPC por dentro

O MPC linear trata o robô como se ele estivesse sempre quase em pé, no plano, e obedecesse na hora. O NMPC corrige as três coisas, em `nmpc.c`:

1. **O pêndulo de verdade.** `dinamica` usa o seno e o cosseno da inclinação. A cada decisão, `anda` simula o plano anterior e tira uma reta em volta de cada passo dele. Com as retas, o custo vira a mesma conta do MPC, ½ uᵀHu + fᵀu. Só que aqui H muda sempre e é montada na placa, 125 vezes por segundo. É uma volta de Gauss-Newton por decisão.
2. **O atraso.** Os torques já enviados ainda não chegaram às rodas. `adianta` anda com eles antes de o plano começar.
3. **A força que falta.** `nmpc_observa` compara o que o modelo previa com o que os sensores mediram. A diferença entra devagar, em uns 2 s, em uma força para a frente e um momento no corpo. O plano já conta com os dois: na rampa, mira a inclinação que segura o robô.

As derivadas estão escritas à mão, para não gastar tempo com diferenças. Os testes comparam o plano com o do Python, que as calcula por outro método.

**Ele não é melhor que o MPC linear no simulador.** Em 2.700 ensaios com robôs realistas novos, caiu 321 vezes contra 272 do MPC mais preciso, sobretudo na lombada e com defeitos 50% além do treino. A posição empata no total: ele é melhor na rampa e no degrau, e pior na lombada. Nos 280 robôs usados para ajustá-lo, as quedas pareciam empatar. Acreditar mais rápido na força estimada deixa o robô até 5 mm mais preciso, mas ele cai mais. Só o seno e o cosseno não mudam nada: perto do equilíbrio, a reta já basta.

**Para incluir outro controlador:** escreva uma função que recebe o `Controle` e devolve as quatro ações, dê um número a ela em `protocolo.h` e uma linha em `pensa`, em `sessao.c`. No Python, acrescente o nome em `CONTROLLERS`, em `sim/placa.py`, e uma tecla em `sim/pilotar.py`. No painel, acrescente o nome em `CONTROLADORES` e em `COMANDOS`, em `tela.rs`, e aumente o `placar` em `estado.rs`.

## O protocolo

Os mesmos bytes pela USB e por UDP, em *little-endian*, com `float` de 32 bits:

```
0xA5 0x5A | tipo | tamanho | conteúdo | CRC-16/CCITT (byte alto primeiro)
```

| Tipo | Direção | Conteúdo |
|---|---|---|
| 1 `INICIO` | computador → placa | controlador, leitura, pedido e ângulo inicial dos servos |
| 2 `PASSO` | computador → placa | número do passo, controlador, duas leituras e o próximo pedido |
| 3 `SAIDA` | placa → computador | número do passo, quem decidiu, 4 ações, comandos dos próximos dois períodos, tempo gasto e motivo do desligamento |
| 4 `ERRO` | placa → computador | o último passo aceito |
| 5 `MEIO` | computador → placa | número do passo e a leitura do meio, só para os clássicos |

Os campos estão em [`protocolo.h`](src/protocolo.h) e [`controle.h`](src/controle.h). Repetir um `PASSO` é seguro: a placa devolve a mesma resposta sem andar de novo. Se um passo for pulado, ela responde `ERRO`.

## Wi-Fi

1. Copie `src/wifi_segredo.exemplo.h` para `src/wifi_segredo.h` e preencha nome e senha. O Git ignora a cópia. O ESP32 só entra em redes de 2,4 GHz.
2. Grave de novo e abra `pio device monitor`. A placa mostra o comando com o endereço dela.
3. Feche o monitor e rode `python -m sim.pilotar --wifi ENDEREÇO`.

Pelo Wi-Fi a simulação anda em câmera lenta: veja os tempos no [README de cima](../README.md#pelo-wi-fi).

Sem o arquivo, o Wi-Fi nem liga. A senha fica gravada dentro do programa, na memória da placa. A porta UDP 5179 não tem senha: use em uma rede de confiança.

## Testes

```bash
python -m unittest tests.test_hil tests.test_export_c   # na pasta do projeto
```

Eles compilam estes arquivos no computador e conferem que as 296 entradas batem com as do treino, que a memória guarda os mesmos números do Python e não para com um clássico no comando, que a rede, o LQR, o PID e os dois MPCs agem como os do Python, que o plano dos MPCs é o melhor mesmo no limite do motor, que a força estimada na rampa é a da gravidade, e que mensagem estragada, repetida ou pulada é tratada certo. `tests.test_seguranca` provoca cada falha com todos os controladores. Também trocam de controlador a cada meio segundo com o robô andando.

## Antes de ligar motores de verdade

Falta neste código: ler a IMU e os encoders, compensar a tensão do motor e medir a bateria.

O desligamento já decide, mas **ainda não corta nada físico**: `corta_motores`, em `main.c`, está vazia. Antes do primeiro motor:

1. Ligue nela o pino que habilita a ponte H.
2. Ponha um resistor que mantenha esse pino desligado enquanto o ESP32 reinicia ou está sem programa.
3. Baixe `SILENCIO_US`, em `seguranca.c`, de meio segundo para perto de dois ciclos. O valor de hoje só serve porque o simulador espera.
4. Tenha uma chave física na bateria. Programa nenhum substitui isso.
