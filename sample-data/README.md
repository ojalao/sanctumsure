# Sample data (fictional)

`demo-church-register.csv` is a fictional church register for trying the denomination bulk import
with the demo account `denomination.admin@demo.sanctumsure.example`. Every name, address, postcode
(`ZZ` postcodes do not exist), email and charity number is made up. It deliberately includes problems
the import should catch:

| Row | What it tests |
|---|---|
| 2, 3 | Clean rows; "Riverside (Demo)" district does not exist yet (create it, or the rows are rejected) |
| 4 | A charity number (shown as "declared", not confirmed) |
| 5 | Grace Baptist Church already exists in the demo denomination: possible duplicate |
| 6 | Invalid postcode, income and email: warnings, row still imported without those values |
| 7 | "Eastern Region (Demo)" does not exist |
| 9 | Same church as row 2: duplicate within the file |
| 10 | No church name: rejected |
