# Sports odds for Home Assistant

The next game of your teams with its spread, total, best moneyline and win chance, as sensors you can put on a dashboard or use in automations.

![A Home Assistant dashboard with the win chance, next game, spread, total and best moneyline of two teams](images/dashboard.png)

Leagues: NFL, college football, NBA, WNBA, college basketball, NHL, MLB, Premier League, UEFA Champions League, La Liga, Serie A, Bundesliga, Ligue 1, MLS and Liga MX.

Prices come from [ParlayAPI](https://parlay-api.com/?utm_source=homeassistant&utm_medium=readme&utm_campaign=ha_sports_odds), which reads about 30 sportsbooks, exchanges and fantasy apps. This integration is made by ParlayAPI.

## Install

1. Open the repository in [HACS](https://hacs.xyz) with this button and download it:

   [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=JacobiusMakes&repository=ha-sports-odds&category=integration)

   Or by hand: in the HACS menu at the top right choose **Custom repositories**, add `https://github.com/JacobiusMakes/ha-sports-odds` with the type **Integration**, and download **Sports Odds (ParlayAPI)**.
2. Restart Home Assistant.
3. Get a [free key](https://parlay-api.com/signup?utm_source=homeassistant&utm_medium=readme&utm_campaign=ha_sports_odds): 1,000 credits a month, no card.
4. Go to **Settings > Devices & services > Add integration**, search for **Sports Odds**, paste the key, and pick a league and your teams.

   [![Add integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=parlayapi_odds)

Without HACS: copy `custom_components/parlayapi_odds` into the `custom_components` folder of your configuration, then continue with step 2.

Needs Home Assistant 2026.3 or newer.

## Sensors for each team

| Sensor | Shows | Attributes |
|---|---|---|
| Next game | Start of the next game | opponent, home or away, both teams |
| Opponent | The other team | |
| Spread | The number most sources use, from your team's side: -3 means they are favored by 3 | best price and its source, all prices at that number |
| Total | The over/under number most sources use | best over and under price and their sources |
| Best moneyline | The best price on your team, American format | source, all prices |
| Win chance | The middle of all sources, with the bookmaker's margin taken out | number of sources |

Each league also has a sensor for the credits left on your plan. `prices_from` says when the prices were read.

## Credits

Reading the prices of one league costs 3 credits, however many teams you follow in it. The game list is free. To save credits, prices are read only every 12 hours while the next game is more than a day away, and not at all when no game is listed. After the start of a game the last prices before it stay on show. If prices cannot be read twice in a row, the price sensors become unknown instead of showing old numbers.

| Setting | About the most per league and month |
|---|---|
| Every 30 minutes | 4,500 |
| Every hour | 2,250 |
| Every 3 hours (default) | 750 |
| Every 6 hours | 375 |
| Every 12 hours | 190 |

### NHL and Premier League on the same account

When you add a league, setup tries the first stored key. Leagues using the same key share one allowance. Each balance sensor shows its last reading. Don’t add those balances together.

For 31 days with prices due every time, each league uses three credits per update. Two leagues on a six-hour schedule use 744 credits (31 × 4 × 2 × 3), within the [Free allowance of 1,000](https://parlay-api.com/signup?utm_source=homeassistant&utm_medium=readme&utm_campaign=ha_two_leagues_6h). At the default three-hour interval that becomes 1,488. [Starter includes 20,000 for $5 a month](https://parlay-api.com/signup?tier=starter&utm_source=homeassistant&utm_medium=readme&utm_campaign=ha_two_leagues_3h). The integration requests US-region prices in American format on either plan. League selection does not select a local bookmaker region.

These estimates exclude other applications and extra runs. The schedule above can skip price checks. If you already have an account, [check its balance](https://parlay-api.com/dashboard) before changing your interval. For a payment notice, [review billing privately](https://parlay-api.com/dashboard/billing). Wait before retrying a rate limit. Leave keys, invoice links and raw account responses out of public issues.

## Dashboard example

```yaml
type: vertical-stack
cards:
  - type: gauge
    entity: sensor.baltimore_ravens_win_chance
    name: Ravens win chance
    needle: true
  - type: entities
    title: Baltimore Ravens
    entities:
      - entity: sensor.baltimore_ravens_opponent
        name: Opponent
      - entity: sensor.baltimore_ravens_next_game
        name: Next game
      - entity: sensor.baltimore_ravens_spread
        name: Spread
      - entity: sensor.baltimore_ravens_total
        name: Total
      - entity: sensor.baltimore_ravens_best_moneyline
        name: Best moneyline
      - type: attribute
        entity: sensor.baltimore_ravens_best_moneyline
        attribute: best_source
        name: Best moneyline at
        icon: mdi:store
```

## Automation examples

Tell me when the spread moves:

```yaml
alias: Ravens spread moved
triggers:
  - trigger: state
    entity_id: sensor.baltimore_ravens_spread
conditions:
  - condition: template
    value_template: >
      {{ trigger.from_state and trigger.to_state
         and is_number(trigger.from_state.state) and is_number(trigger.to_state.state)
         and trigger.from_state.state | float != trigger.to_state.state | float }}
actions:
  - action: notify.persistent_notification
    data:
      message: >
        Spread moved from {{ trigger.from_state.state }} to {{ trigger.to_state.state }}
        against {{ states('sensor.baltimore_ravens_opponent') }}.
```

Say the matchup one hour before the game:

```yaml
alias: Ravens play soon
triggers:
  - trigger: time
    at:
      entity_id: sensor.baltimore_ravens_next_game
      offset: "-01:00:00"
actions:
  - action: notify.persistent_notification
    data:
      message: >
        Ravens against {{ states('sensor.baltimore_ravens_opponent') }} in one hour.
        Win chance {{ states('sensor.baltimore_ravens_win_chance') | round(0) }}%.
```

## Good to know

- The team list holds teams with a listed game. Out of season it can be empty; you can still type a full team name.
- Not every source has every game. Prices change, so check the source before relying on one.
- The key is stored by Home Assistant and sent only to `parlay-api.com`, in a request header.
- This shows information. It places no bets.

For people aged 21 or over, where that is lawful. In the US, help with gambling problems is available at 1-800-MY-RESET.

## Problems

Open an [issue](https://github.com/JacobiusMakes/ha-sports-odds/issues) with your integration version, steps to reproduce the problem and the setup message. Keep diagnostics private. They can include your balance, chosen teams and prices.
