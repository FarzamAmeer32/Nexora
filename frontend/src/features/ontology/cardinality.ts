export const CARDINALITY = { one_to_one: 'One to one', one_to_many: 'One to many', many_to_many: 'Many to many' } as const

export const cardinalityLabel = (c: string) => CARDINALITY[c as keyof typeof CARDINALITY] ?? c
