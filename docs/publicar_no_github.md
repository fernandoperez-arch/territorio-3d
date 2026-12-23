# Publicar a plataforma no GitHub Pages

O resultado é um link público, no formato `https://SEU-USUARIO.github.io/territorio-3d/`, que abre em qualquer navegador sem instalar nada.

## Antes de começar

- **O repositório e o site ficam públicos.** No plano gratuito, o GitHub Pages só funciona com repositório público. Qualquer pessoa com o link vê o site. Ele já sai marcado para não aparecer em buscadores.
- **O que não sobe** (regras em `.gitignore`): `data/` (dados brutos, com CPF e nomes), `dados_secundarios_tese/`, `tools/` e o arquivo com os caminhos do seu computador.
- **Trava de segurança.** Se um dado pessoal, um caminho local ou uma chave escapar, a publicação para com o aviso "NÃO PUBLICAR".

Rode os comandos no Terminal, um por vez.

## 1. Entrar na pasta do projeto

```bash
cd "/caminho/ate/territorial-esg-3d"
```

## 2. Conferir se está tudo limpo

```bash
python3 pipeline/s90_publicacao.py
```

Precisa terminar com `ok: nenhum dado pessoal…`.

## 3. Confirmar a conta do GitHub

```bash
gh auth status
```

Se a conta mostrada não for a que você quer usar, rode `gh auth login` e entre com a certa.

## 4. Criar o histórico do projeto

```bash
git init -b main
```

Este comando usa o endereço anônimo do GitHub no lugar do seu e-mail, que ficaria visível no histórico:

```bash
git config user.email "$(gh api user -q '"\(.id)+\(.login)@users.noreply.github.com"')"
```

```bash
git add .
```

```bash
git commit -m "Território 3D: primeira versão pública"
```

## 5. Criar o repositório e enviar

```bash
gh repo create territorio-3d --public --source=. --push
```

## 6. Ligar o GitHub Pages

```bash
gh api --method POST "repos/{owner}/{repo}/pages" -f build_type=workflow
```

Pelo site, o mesmo passo fica em **Settings → Pages → Source → GitHub Actions**.

## 7. Acompanhar e abrir

```bash
gh run watch
```

Quando terminar, este comando mostra o link para enviar:

```bash
gh api "repos/{owner}/{repo}/pages" -q .html_url
```

Links que já abrem na vista certa, para acrescentar ao final do endereço:

| Final do link | Abre em |
|---|---|
| `?raio=50` | globo com o entorno de 50 km |
| `?visao=analise&modo=agua&raio=50` | concentração da água outorgada |
| `?visao=analise&modo=populacao&raio=25` | vulnerabilidade social por setor |
| `?visao=tiles` | sítio industrial em 3D |
| `?aba=riscos` | riscos e contingência |

## Atualizar depois

```bash
git add .
```

```bash
git commit -m "Descreva a mudança"
```

```bash
git push
```

O site se atualiza sozinho a cada envio.

## Se algo der errado

| O que aparece | O que fazer |
|---|---|
| Falha no passo `publicar` na primeira vez | O Pages foi ligado depois do envio. Rode `gh workflow run pages.yml` |
| `NÃO PUBLICAR` | Rode `python3 pipeline/s90_publicacao.py`, depois `git add .`, `git commit` e `git push` |
| Página 404 logo após publicar | Espere alguns minutos e recarregue |
| Quero tirar do ar | **Settings → Pages → Unpublish site**; para apagar tudo, **Settings → Delete this repository** |
