# Guia de Universos

App para o ServerRebelo (Unraid) com a ordem ideal, sem spoilers, para ver 21 universos de filmes e séries. Inclui um sorteio que respeita o que já viste.

## O que faz

- **Sortear:** escolhe o próximo episódio ou filme sem spoilers. Nos universos só sai o próximo passo permitido pela ordem, e nas séries sai sempre o episódio seguinte.
  - Filtros:
    - tempo disponível, ou "acabar até HH:MM";
    - tipo;
    - universo;
    - género;
    - "só o que já está no Plex".
  - Pesos que mudam a probabilidade:
    - séries a meio ×3;
    - "Estreias a chegar" ×5 (só para as estreias que escolheres; desligado por defeito);
    - o que o Maintainerr vai apagar em breve ×3;
    - o que saiu nos últimos dias tem menos peso.
  - "Hoje não" tira um título do sorteio durante 3 dias. A sinopse fica escondida por defeito.
- **Continuar:** tudo o que tens a meio.
- **Universos:** o mapa com o progresso real, lido do Scrob.
  - Mostra o estado de cada título: No Plex, Pedido ou Pedir.
  - "Pedir o que falta" calcula os GB e compara com o espaço livre antes de pedir.
  - Podes corrigir correspondências erradas do TMDB.
- **Calendário:** Sonarr, Radarr e as estreias dos universos. Tem um link `.ics` para subscrever no telemóvel.
- **Novidades:** o que chegou ao Plex (pedidos feitos na app, títulos dos universos, novas temporadas do que tens a meio), com contador no separador.
- **Estatísticas:** o teu ano (horas, episódios, filmes, séries do ano, horas por mês, maior maratona, recorde de dias seguidos) e conquistas por universo e por saga.
- **Abandonadas:** séries paradas há mais de 60 dias, com duas opções: retomar, ou desistir (marca como abandonada no Scrob).

## Fontes de dados

| Serviço | Para quê |
|---|---|
| Scrob (`/api/proxy`, API key) | histórico, próximo episódio, abandonar séries |
| Seerr | metadados TMDB, se está no Plex, link Plex, pedidos, watchlist |
| Radarr / Sonarr | espaço livre, calendário |
| Maintainerr | o que vai ser apagado |

As API keys ficam só nas variáveis do contentor. Os dados próprios da app ficam em `/data/guia.db` (SQLite): correspondências, cache, sorteios e definições.

## Instalar e atualizar no Unraid

```bash
# terminal (Unraid)
cd /mnt/user/appdata/guia-universos
git clone https://github.com/tiagorebelo97/guia_universos.git src   # só da 1.ª vez
cd src && git pull && bash install.sh
```

O `install.sh` faz o seguinte:
1. Lê as API keys diretamente dos contentores. Se alguma faltar, pede-a sem a mostrar no ecrã.
2. Faz o build da imagem.
3. Recria o contentor em `br0` com o IP `192.168.0.22`. Para outro IP: `IP=192.168.0.x bash install.sh`.

Abre em `http://192.168.0.22:8080`.

## Editar universos

Os dados estão em `app/universes.json`. Cada título tem os seguintes campos:
- `grade`: `e` essencial, `r` recomendado, `q` quando quiseres, `x` dispensável.
- `seasons` e `episodes`: intervalos.
- `after`: dependência explícita.
- `upcoming`: ainda não estreou.

A ordem do ficheiro é a ordem de visualização.
