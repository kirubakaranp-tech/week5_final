# Search comparison

Hit: the chunk with the answer is in the top 3 results.

```
Hit rate @3: BM25 6/10 | Vector 9/10 | Hybrid 7/10 | Hybrid + rerank 9/10
```

| Type | Question | BM25 | Vector | Hybrid | Hybrid + rerank |
|---|---|---|---|---|---|
| code | What is policy HR-LV-01 about? | Y | Y | Y | Y |
| code | What does IT-SEC-02 say about passwords? | Y | Y | Y | Y |
| code | Show leave request LR-1042 | Y | N | N | Y |
| code | Leave balance of employee E017 | Y | Y | Y | Y |
| code | What is extension 4357 for? | Y | Y | Y | Y |
| meaning | Do my remaining days off roll over into January? | N | Y | Y | Y |
| meaning | Someone took my office computer from my car, what now? | N | Y | Y | Y |
| meaning | Am I allowed to do my job from my house some days? | N | Y | N | Y |
| meaning | How do I get money back for things I paid for at work? | N | Y | N | N |
| meaning | What if I am often not on time in the morning? | Y | Y | Y | Y |
