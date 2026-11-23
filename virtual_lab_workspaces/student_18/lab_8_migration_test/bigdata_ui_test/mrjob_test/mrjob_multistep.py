import re

from mrjob.job import MRJob
from mrjob.step import MRStep


class MRWordFrequencyDistribution(MRJob):

    def steps(self):
        return [
            MRStep(
                mapper=self.mapper_get_words,
                combiner=self.combiner_count_words,
                reducer=self.reducer_count_words
            ),
            MRStep(
                mapper=self.mapper_make_frequency_key,
                reducer=self.reducer_count_frequency
            )
        ]

    # STEP 1: Extract words
    def mapper_get_words(self, _, line):
        for word in re.findall(r"[a-zA-Z0-9_]+", line.lower()):
            yield word, 1

    # STEP 1: Combiner
    def combiner_count_words(self, word, counts):
        yield word, sum(counts)

    # STEP 1: Reducer
    def reducer_count_words(self, word, counts):
        yield word, sum(counts)

    # STEP 2: Convert word counts into frequency groups
    def mapper_make_frequency_key(self, word, count):
        yield f"words_appearing_{count}_times", 1

    # STEP 2: Count words in each frequency group
    def reducer_count_frequency(self, frequency, counts):
        yield frequency, sum(counts)


if __name__ == '__main__':
    MRWordFrequencyDistribution.run()
