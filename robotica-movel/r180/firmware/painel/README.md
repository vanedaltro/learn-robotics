# Painel do R180

Mostra no terminal o que o robô simulado sente e o que o controlador decide, ao vivo, e manda comandos para a simulação. Escrito em Rust com a [Termite](https://github.com/vanedaltro/termite).

![O painel ao vivo](../imagens/painel.png)

```bash
cargo run --release                   # q ou Esc fecha
cargo run --release -- --retrato 5    # ouve 5 segundos e imprime uma tela em texto
cargo test
```

Use um terminal de pelo menos 150 colunas por 40 linhas. Abrir, fechar ou travar o painel não afeta a simulação.

| Quadro | O que mostra |
|---|---|
| Entradas | ângulos, giros, velocidade estimada e quanto falta até o ponto pedido |
| Saídas | as quatro ações do controlador, o torque de cada roda e o ângulo de cada servo |
| Placa | qual controlador decidiu, o ciclo de controle medido e o previsto, o tempo de conta, a espera pela placa e as mensagens repetidas |
| Mapa | o parque visto de cima, com o robô (a seta aponta para a frente dele) e o rastro da tentativa. O robô caído vira um ✖ |
| Por dentro | a conta do controlador que está no comando, passo a passo |
| Gráficos | inclinação, rolagem e torques dos últimos 10 segundos. A tecla G troca o quadro Por dentro por eles |
| Placar | de cada controlador: tempo no comando, quedas, erro médio e esforço |

## Comandos

Ao pilotar, clique nos botões ou use as teclas, com o terminal em foco:

| Tecla | O que faz |
|---|---|
| 1 a 5 | rede, LQR, PID, MPC ou NMPC |
| R | recomeça |
| E | empurra por trás |
| L | empurra para a esquerda |
| G | mostra os gráficos ou a conta por dentro |
| F | trava a IMU, para ver o desligamento de segurança |
| Tab e Enter | escolhe e aperta um botão |
| q | fecha o painel |

## Por dentro de cada controlador

- **Rede:** cada ponto é um número. À esquerda, as 296 entradas; ao lado, em GRU, os 64 números que a rede lembra do ensaio inteiro; no meio, o que saiu dos 256 neurônios de cada camada; à direita, as quatro ações. Verde é positivo, laranja é negativo e apagado é perto de zero.
- **LQR:** quanto torque cada medida pede, já multiplicada pelo ganho. A soma é o torque comum das rodas.
- **PID:** o laço de fora transforma o erro de posição em velocidade e depois em inclinação pedida. O de dentro transforma a falta de inclinação e o giro em torque.

![Por dentro do LQR e do PID](../imagens/por-dentro.png)

- **MPC:** as barras são os 15 torques planejados para os próximos 120 ms. A verde é a que vai para as rodas agora, as laranja ainda vão mudar, e as vermelhas estão no limite do motor. Ao lado, onde o modelo acha que o robô estará e quanto estará inclinado.

![Por dentro do MPC, logo depois de uma lombada](../imagens/por-dentro-mpc.png)

*A lombada inclinou o robô. O plano usa a força máxima em cinco passos, para trazer o corpo de volta, e depois freia.*

- **NMPC:** o mesmo desenho, com o limite de 35 mN·m. **Estimado** é a força para a frente e o momento no corpo que ele acha que faltam no modelo. Na rampa, a força é a da gravidade.

![Por dentro do NMPC, subindo uma rampa](../imagens/por-dentro-nmpc.png)

*Estas imagens foram feitas sem placa, com o mesmo código em C rodando no computador.*

A placa só manda a decisão, para não gastar tempo. O quadro vem de uma cópia do mesmo código em C, no computador, que recebe as mesmas mensagens. A última linha diz se ela chegou à mesma ação da placa. Se não chegou, o programa gravado provavelmente é de outra versão. Nos clássicos, o quadro mostra só o torque comum: o rumo e as pernas seguem uma conta à parte.

## Como ler os números

- **Ciclo medido** é o tempo de relógio entre duas decisões: perto de 8 ms com a rede e de 4 ms com os clássicos.
- **Espera, em 8 ms** é quanto desse tempo a simulação ficou esperando a placa. Acima de 8 ms, ela atrasa.
- **Erro médio** é a distância até o ponto pedido, como o robô a estima. **Esforço** é o torque eficaz das rodas: menor gasta menos bateria.
- **O placar não é uma prova.** Cada controlador passou por onde você o levou. Para comparar, use o mesmo caminho com todos ou veja as provas sorteadas do plano.
- **MOTORES DESLIGADOS** aparece com o motivo quando a segurança da placa corta: `tombou`, `sensor` ou `atraso`. Só o tombo conta como queda do controlador.
- **PLACA NÃO ENCONTRADA** aparece em vermelho quando a placa some. A simulação continua sem controlador, e esse tempo e essas quedas não entram no placar.

As mensagens são JSON por UDP em `127.0.0.1:5180`, 31 por segundo. O formato está em [`src/estado.rs`](src/estado.rs), e quem manda é a classe `Panel` de `sim/hil.py`. Os comandos voltam pelo mesmo caminho, uma palavra por mensagem, e só são aceitos deste computador.

A velocidade e os erros mostrados são os que o Python calcula com as mesmas leituras, e os testes conferem que o C chega aos mesmos números.
